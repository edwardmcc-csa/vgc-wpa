# Runbook

This is for anyone who needs to start the local battle server, run the log
parser, run the tests, split the data, or run the metric report, and has
never touched this repository before. You
do not need to know how to write code to follow this - every command is
meant to be copied and pasted exactly as written, from a terminal opened in
the repo's top-level folder (the one containing `pyproject.toml`).

If a command fails, the "If something goes wrong" section near the bottom
covers the problems we've actually hit. If your problem isn't there, stop
and ask rather than guessing - see `docs/WEEK1-DISPATCH.md`'s rules of
engagement.

Windows notes are called out explicitly; everything else works the same on
Windows (in Git Bash or PowerShell), macOS, and Linux.

---

## 1. One-time setup

You only need to do this once per computer.

1. **Install prerequisites**, if you don't already have them:
   - Python 3.10 or newer
   - Node.js (any recent version)
   - Git

2. **Get the code, including its submodule.** This repository depends on a
   specific, pinned copy of Pokémon Showdown, kept as what Git calls a
   "submodule" - a second repository nested inside this one, checked out to
   an exact commit. If you already cloned this repo without its submodule,
   run this from the repo root:
   ```
   git submodule update --init --recursive
   ```
   This downloads the `pokemon-showdown/` folder. Do not `git clone` the
   Pokémon Showdown server separately - it has to be this exact pinned
   version, recorded in `docs/PINNED-VERSIONS.md`.

3. **Install the Showdown server's own dependencies:**
   ```
   cd pokemon-showdown
   npm install
   cd ..
   ```
   (Run each line one at a time. `cd ..` returns you to the repo root
   afterwards - you'll need to be there for the rest of this document.)

4. **Create the server's config file.** This file is intentionally not
   checked into Git (it's the kind of file people customize per-machine), so
   it needs to be created once from the provided example:
   - Windows (PowerShell): `copy pokemon-showdown\config\config-example.js pokemon-showdown\config\config.js`
   - Windows (Git Bash) / macOS / Linux: `cp pokemon-showdown/config/config-example.js pokemon-showdown/config/config.js`

   You don't need to edit this file - the defaults (including port 8000)
   are what everything else in this document expects.

5. **Install the Python dependencies:**
   ```
   pip install -e ".[dev]"
   ```
   This installs everything needed to run the parser and the tests. If this
   command fails specifically because of a package called `open-spiel`, that
   is a known issue (see "If something goes wrong" below) - it is not
   required for anything in this runbook.

That's the whole one-time setup. Everything below can be run any number of
times after this.

---

## 2. Starting the local battle server

Some of the tests, and some future work on this project, need a local copy
of the Pokémon Showdown battle server running on your own machine (not the
public pokemonshowdown.com site). To start it:

```
cd pokemon-showdown
node pokemon-showdown start --no-security
```

Wait for output that looks like this:
```
RESTORE CHATROOM: lobby
RESTORE CHATROOM: staff
```

That means it's running and listening on `http://localhost:8000`. Leave
that terminal window open for as long as you need the server - closing it
(or pressing Ctrl+C in it) stops the server. Open a *new* terminal window,
back in the repo root, for anything else in this document.

You do **not** need this server running to run the parser (Section 3) or
the automated tests (Section 4) - those replay saved battle logs offline.
It matters if you're doing anything involving live battles.

---

## 3. Getting battle data and running the parser

The parser turns raw Pokémon Showdown battle logs into the structured data
files ("trajectories") used downstream. This section downloads a
ready-made set of logs and runs the parser over them.

1. **Download the pre-scraped battle logs.** From the repo root, run:
   ```
   python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='cameronangliss/vgc-battle-logs', repo_type='dataset', local_dir='battle_logs')"
   ```
   This downloads about 600MB into a new `battle_logs/` folder. It also
   adds a `README.md` file, a `.gitattributes` file, and a hidden `.cache`
   folder that aren't battle logs - delete those three (the two files and
   the whole `.cache` folder) from `battle_logs/` afterwards, or the parser
   will crash trying to read them as if they were log files.

2. **Run the parser:**
   ```
   python -m vgc_bench.logs2trajs --num_workers 4
   ```
   `--num_workers 4` tells it to use 4 CPU cores at once. Set it to roughly
   the number of cores your computer has, but see the memory warning below
   before setting it any higher.

   This takes a while - on a 16-core machine, parsing the full dataset
   (about 89,000 battles) took about an hour. You'll see progress lines
   like:
   ```
   processing 6905 logs_gen9championsvgc2026regma logs...
   prepared 13808 trajectories with 131910 transitions (0 discarded trajs, 2 failed traj reads)
   ```
   A handful of "failed traj reads" out of tens of thousands is normal and
   expected (some real battle logs have quirks the parser doesn't handle -
   see `docs/WEEK1-DISPATCH.md` for the threshold that would mean something
   is actually wrong: more than 5% failing).

   The output lands in a new `trajs/` folder as many small `.pkl` files -
   these are the structured, ready-to-use battle records.

   **Memory warning:** one of the four log files
   (`logs_gen9championsvgc2026regmabo3.json`) is much larger than the
   others and holds every battle in memory before saving anything to disk.
   On a machine with less than about 20GB of RAM, running the command above
   over the *full* dataset in one go can crash partway through (the
   computer runs out of memory, not a bug in your command). If that
   happens:
   - Lower `--num_workers` (try 2), which reduces how much is held in
     memory at once, and try again.
   - If it still crashes, ask an engineer to run it in smaller batches
     instead of the whole file at once - we do have a proven way to do
     this without editing any of the parser's own code, it's just more
     involved than a single command.

---

## 4. Running the automated tests

This checks that nothing is broken. From the repo root:

```
python -m pytest
```

(Not just `pytest` on its own - depending on how Python is set up on your
machine, the plain `pytest` command may not be found even though it's
installed. `python -m pytest` always works.)

A healthy run ends with a line like:
```
86 passed, 5 skipped in 21.23s
```

"Skipped" tests are expected - a few tests only run when extra setup (like
an LLM API key) is present, and are intentionally skipped otherwise.
Anything that says "failed" or "error" means something is actually wrong -
stop and report it rather than re-running things or guessing at a fix
(see the dispatch's rules of engagement).

You don't need `battle_logs/` or `trajs/` (Section 3) to run the tests -
they use a small set of sample battles that are already checked into the
repository, specifically so the tests work without any of that setup.

The same tests run automatically in GitHub Actions on every change pushed
to this repository - look for a green checkmark (or red X) next to the
latest commit on GitHub, or check the "Actions" tab.

---

## 5. Running a live battle

Sections 3-4 work from saved battle logs. This section actually plays a
battle: two computer-controlled players connect to your local server
(Section 2) and play a real VGC doubles game to completion, move by move.

1. Make sure the local server (Section 2) is running in its own terminal
   window first. This will not work without it.
2. In a different terminal, from the repo root:
   ```
   python -m wpa.battle
   ```
3. You'll see one line of output once the battle finishes, for example:
   ```
   battle battle-gen9championsvgc2026regma-1294: finished=True, winner=RandomPlayer 1
   ```
   That's it - a full battle, played and decided, in a few seconds.

Both players choose moves randomly (they're a simple baseline, not a real
strategy) - this proves the plumbing works end to end, not that the players
are any good. Which exact regulation/format they play is read from
project configuration, not typed into this command - see
`docs/DEFINITIONS.md` if you want to know which one is currently active.

---

## 6. Running the volume test

This plays 100 battles back to back (instead of just one) and checks that
enough of them finish without crashing. It's the same idea as Section 5,
just at scale, and it also needs the local server running.

1. Make sure the local server (Section 2) is running.
2. From the repo root:
   ```
   python -m pytest -m volume_full -v
   ```
3. This takes about a minute (100 real battles played one after another).
   A healthy result looks like:
   ```
   tests/test_battle_volume.py::test_hundred_battles_stay_within_dispatch_failure_threshold PASSED
   ```

This specific test is normally skipped when you just run `python -m
pytest` (Section 4) - a smaller 10-battle version runs instead, so the
everyday test command stays fast. `-m volume_full` is what asks for the
full 100-battle version specifically.

If this reports more than 2 failed battles out of 100, stop and report it
rather than re-running - see the Week 2 dispatch's rules of engagement.

---

## 7. Regenerating fixtures

`tests/fixtures/battles/` holds 20 saved example battles used by the
automated tests - each one is a real battle's log plus the turn-by-turn
information extracted from it (see `tests/fixtures/README.md` for what
each one is and why it was chosen). You don't need to touch these to do
normal work; this section is for the rare case where one needs
regenerating (for example, if the extraction logic in `wpa/state.py`
changes and the saved results need to be refreshed).

Given a battle log you already have (for example, one from
`battle_logs/` - see Section 3 to download those), this saves it as a
fixture:

```
python -c "
import asyncio, json
from threading import Thread
from pathlib import Path
from wpa.fixtures import build_fixture, save_fixture

loop = asyncio.new_event_loop()
Thread(target=loop.run_forever, daemon=True).start()

logs = json.load(open('battle_logs/logs_gen9championsvgc2026regmb.json', encoding='utf-8'))
tag = next(iter(logs))
timestamp, log = logs[tag]

fixture = build_fixture(tag, timestamp, 'p1', log, loop)
path = save_fixture(fixture, Path('tests/fixtures/battles'), 'my_fixture_name')
print('wrote', path, 'with', len(fixture.states), 'states')
loop.call_soon_threadsafe(loop.stop)
"
```

Change the file name, the `tag` selection, and `my_fixture_name` to
whatever battle and name you actually want. This does not need the local
server running - it works from a saved log, the same way Section 3's
parser does.

This does **not** regenerate the exact 20 fixtures already in the repo -
which specific battles were chosen, and why, is a curation decision
documented in `tests/fixtures/README.md`, not something a single command
reproduces. This command is the mechanical part: turning one battle log
you've already picked into a saved fixture file.

---

## 8. Where things live

- `pokemon-showdown/` - the pinned battle server (Section 2). Not ours;
  don't edit it.
- `vgc_bench/` - the original vgc-bench code we forked. Not ours to edit
  either, so that we can pull in their future fixes cleanly.
- `wpa/` - our own code, kept separate from `vgc_bench/` for that reason.
- `battle_logs/` - downloaded raw battle logs (Section 3). Not checked into
  Git - it's regenerated by the download command, and it's large.
- `trajs/` - the parser's output (Section 3). Also not checked into Git,
  also regenerated, also large.
- `wpa_states/` - the output of the re-parse (Section 9): our own, much
  smaller records, one file per battle per player. Not checked into Git,
  also regenerated.
- `splits.json` - the output of the splitter (Section 10): which split
  every game belongs to. Not checked into Git, also regenerated.
- `tests/` - our own tests (for the code in `wpa/`), including
  `tests/fixtures/battles/` - the 20 saved example battles from Section 7,
  documented in `tests/fixtures/README.md`.
- `unit_tests/` and `integration_tests/` - the original vgc-bench project's
  own tests.
- `docs/` - documents like this one, plus the project's pinned dependency
  versions (`PINNED-VERSIONS.md`) and the original planning documents.

---

## 9. Running the re-parse and checking set fields

The Section 3 parser produces vgc-bench's own format. The **re-parse**
produces ours: turn-by-turn battle records from `wpa/state.py`, including
the best-of-three set information (which set a game belongs to, which game
of the set it is, and the set score going into it). It reads the same
`battle_logs/` folder from Section 3, so do that section's download step
first. It does not need the local server running.

1. **Run the tests first.** From the repo root:
   ```
   python -m pytest tests/test_reparse.py
   ```
   Every line should end in "passed". If anything fails, stop and write down
   the exact error message - do not start the re-parse.

2. **Run the re-parse:**
   ```
   python -m wpa.reparse --num_workers 4
   ```
   This takes about an hour. Leave the window open. It prints a line when it
   starts each log file and another when it finishes it, for example:
   ```
   parsing 6905 logs_gen9championsvgc2026regma logs...
     13808/13810 succeeded, 2 failed
   ```
   The output lands in a new `wpa_states/` folder, one `.json` file per
   battle per player (`-p1` and `-p2`). Running it again is safe: each file
   is simply overwritten. Only run it again if something went wrong or the
   project has agreed to a new one - the full run is deliberately done once
   per schema change.

   If the computer runs out of memory, lower `--num_workers` (try 2). The
   re-parse saves each battle as soon as it finishes instead of holding the
   whole file in memory, so it is far less likely to hit the Section 3
   memory problem.

3. **Read the summary at the end.** When it finishes it prints a block
   starting `=== wpa re-parse summary ===`. The lines that matter:
   - `failed:` - the count of battles that could not be parsed. On the
     real data this is **2** (one battle, counted once per player:
     `gen9championsvgc2026regma-2617076884`). More than 5% of `attempted`
     means something is wrong - stop and report it.
   - `bo3 states missing set_id` and `bo3 states missing game_index` -
     on the real data both are **71**, not 0. Those 71 states are one
     best-of-5 match (three games) that sits in the best-of-3 file; it is
     outside the format and is expected. Any other number means set
     information was lost - run the check in step 4.
   - `bo3 states missing score` - the same 71 on the real data. A game 2
     whose game 1 log is not in the data can add a few more; that is a
     known, documented gap.
   - `wall clock` and `bytes written` - how long it took and how much disk
     it used. Copy these into your report.

4. **Check every file's set fields.** After the re-parse, run:
   ```
   python -m wpa.check_set_fields
   ```
   It reads all the best-of-three files in `wpa_states/` (a few minutes) and
   prints a `=== wpa set-field check ===` block. On the real data it reports
   71 states missing each field, in 6 files, all from the best-of-5 match
   above: `gen9championsvgc2026regmabo3-2614987695`, `-2614990439` and
   `-2614996363` (each with a `-p1` and `-p2` file). Anything beyond those
   6 files means set information was lost - stop and report it. It only
   reads files; it never changes them.

5. **Look at one record's set fields.** Any bo3 file works. This prints how
   many states are in the file, then the set fields for the first four:
   ```
   python -c "import json; s=json.load(open('wpa_states/gen9championsvgc2026regmabo3-2580300180-p1.json')); print(len(s), 'states'); [print('turn', x['turn'], 'decision', x['decision_index'], 'set', x['set_id'], 'game', x['game_index'], 'score', x['set_score_entering_game']) for x in s[:4]]"
   ```
   Replace the file name with any other `...bo3...` file in `wpa_states/`.
   A good result looks like:
   ```
   3 states
   turn 0 decision 0 set gen9championsvgc2026regmabo3-2580300179 game 1 score [0, 0]
   turn 1 decision 0 set gen9championsvgc2026regmabo3-2580300179 game 1 score [0, 0]
   turn 1 decision 1 set gen9championsvgc2026regmabo3-2580300179 game 1 score [0, 0]
   ```
   What each field means:
   - `set` - the best-of-three this game belongs to. Every game in the same
     set shows the same value.
   - `game` - 1, 2, or 3.
   - `score` - games won by each side *before* this game starts, so game 1
     is always `[0, 0]`.

   Files whose name does not contain `bo3` are single games and show `None`
   for all three fields. That is correct, not a bug.

---

## 10. Splitting the data into train, validation and test

Before we can say whether any model is good, some games have to be kept
hidden from it. This step decides, once and for good, which games are used
for what:

- **train** - what a model learns from (about 80%)
- **validation** - what we measure and tune against (about 10%)
- **test** - the final exam, looked at as rarely as possible (about 10%)

The important word is *leak-proof*. If one half of a best-of-three set were
in train and the other half in test, the model would be tested on a match it
has partly seen, and every score would look better than it really is. So the
splitter keeps things together: both players' views of the same game, every
game of the same best-of-three set, and games that share the same pair of
teams all land in the same split. It also does this separately for each
format (Regulation M-A and Regulation M-B are never mixed - see
`docs/DEFINITIONS.md` section 15).

It reads `wpa_states/` from Section 9, so do that first. It does not need
the local server.

1. **Run the tests first.** From the repo root:
   ```
   python -m pytest tests\test_formats.py tests\test_splits.py tests\test_archetypes.py
   ```
   The last line should say `84 passed`, with nothing failed or skipped. If
   anything fails, stop and write down the exact error message.

2. **Run the splitter:**
   ```
   python -m wpa.splits --out splits.json
   ```
   It reads about 178,000 files, so expect several minutes, possibly
   longer on a slow disk. Leave the window open. If the computer struggles,
   add `--num_workers 2`.

   On the real data the first run printed this:
   ```
   === wpa splits ===
   proportions: train 0.80, validation 0.10, test 0.10 (salt wpa-splits-v1)
   dropped: 6 files, 71 states (best-of-three files with no set information)
   regma:
     train       40502 units (79.8%),  67508 games, 135016 files,  1396571 states
     validation   5167 units (10.2%),   8694 games,  17388 files,   178823 states
     test         5108 units (10.1%),   8532 games,  17064 files,   175775 states
     independent groups: 48022 (of 50777 units); largest group: 28 units
   regmb:
     train        1824 units (80.7%),   3366 games,   6732 files,    69761 states
     validation    199 units ( 8.8%),    366 games,    732 files,     7799 states
     test          237 units (10.5%),    435 games,    870 files,     9254 states
     independent groups: 2218 (of 2260 units); largest group: 6 units
   wrote splits.json
   ```
   If your numbers differ, the data in `wpa_states/` is different from the
   data this runbook was written against. That is not necessarily a problem,
   but note it in your report.

3. **How to read it.**
   - A **unit** is the thing that is never split: one best-of-three set
     counts as one unit, and a single game counts as one unit. A game is one
     battle; it has two **files** (one per player's point of view); a
     **state** is one decision point within it.
   - The percentages are close to 80 / 10 / 10 but not exact, and the
     smaller format wanders more (Regulation M-B validation is 8.8%). That
     is expected: whole groups of linked games move together, so the
     splitter cannot slice the data to the exact percent. Do not try to
     "fix" it.
   - `dropped: 6 files, 71 states` is the best-of-5 match from Section 9. It
     is outside the format, so it is left out of every split. Any other
     number here means something changed - stop and report it.
   - **Independent groups** is how many separate clumps of linked games
     there are. Many small groups is good; one giant group would make the
     split impossible.

4. **What `splits.json` is.** It lists which split every game belongs to,
   and it is what the metric report (Section 11) reads. Running the
   splitter again on the same data gives the identical answer every time,
   so it is safe to delete and regenerate. Do **not** commit it to Git, and
   do **not** put it inside `wpa_states/` (see "If something goes wrong").
   If `wpa_states/` changes, for example after a new re-parse, run the
   splitter again and use the new file - never mix an old `splits.json`
   with new data.

5. **Leave the settings alone.** `--salt`, `--train`, `--validation` and
   `--test` change who lands in which split, which makes every earlier
   number impossible to compare with later ones. Only change them if the
   project has agreed to.

There is also an experimental `--archetype_holdout 0.1` option that sets
aside whole kinds of team (instead of random games) as the test set, to
check how a model copes with teams it has never seen. That definition is a
*proposal* awaiting sign-off - see `docs/WEEK4-DISPATCH.md` - so do not use
numbers from it for anything official.

---

## 11. Running the metric report (the v0 baseline)

This is the project's yardstick. A deliberately simple, hand-written
predictor - no machine learning - guesses each side's chance of winning at
every decision point, and the report grades those guesses against what
actually happened. Any later, smarter model has to beat these numbers to
earn its place. The report is always **per format**; the two formats are
never averaged into one headline number.

The predictor is simple: count each side's remaining health (plus one point
for every Pokémon it brought that we haven't seen yet) and turn the
difference into a percentage. It is known to ignore many things - timers
such as Tailwind and Trick Room, speed, and the team sheet - and it prints a
list of those at the top of the report.

It needs `wpa_states/` (Section 9) and `splits.json` (Section 10). It does
not need the local server.

1. **Run the tests first:**
   ```
   python -m pytest tests\test_metrics.py tests\test_baseline.py
   ```
   The last line should say `75 passed`. (On a computer without the
   `poke_env` package two tests are skipped, giving `73 passed, 2 skipped`;
   that is fine too.) Anything "failed" means stop and report it.

2. **Run the report:**
   ```
   python -m wpa.baseline --splits splits.json
   ```
   It reads the validation games only (about 18,000 files), so it is
   quicker than the splitter - expect several minutes. If you leave out
   `--splits splits.json` it works the splits out for itself first, which
   adds the splitter's whole running time, so use the file.

   The report starts with the baseline's list of known blind spots, then one
   block per format. Here is the Regulation M-A part from the first run
   (the trend table is shortened):
   ```
   regma: 161435 undecided states in 8694 games (17388 decided states set aside)
     Brier 0.2198 (coin flip 0.25; skill +0.121); including decided states 0.1984
     0.0-0.1  n=592      predicted 0.078  observed 0.064  gap 0.014
     0.1-0.2  n=5360     predicted 0.160  observed 0.132  gap 0.028
     0.2-0.3  n=13107    predicted 0.257  observed 0.257  gap 0.000
     0.3-0.4  n=17276    predicted 0.352  observed 0.372  gap 0.020
     0.4-0.5  n=20228    predicted 0.450  observed 0.486  gap 0.035
     0.5-0.6  n=71258    predicted 0.514  observed 0.519  gap 0.005
     0.6-0.7  n=16312    predicted 0.647  observed 0.709  gap 0.061  <-- outside tolerance
     0.7-0.8  n=11461    predicted 0.743  observed 0.817  gap 0.074  <-- outside tolerance
     0.8-0.9  n=5136     predicted 0.840  observed 0.921  gap 0.080  <-- outside tolerance
     0.9-1.0  n=705      predicted 0.924  observed 0.974  gap 0.051  <-- outside tolerance
     calibration bins outside tolerance: 4
     trend (reported, not a gate): mean predicted WP by Pokemon remaining ...
       ...
     trend: WP rose in 100% of 12 'opponent loses one Pokemon' steps
   ```

3. **How to read it.**
   - **Brier** is the average squared miss between the predicted chance and
     what happened (1 for a win, 0 for a loss). Lower is better. A predictor
     that always says "50%" scores 0.25, which is printed as the coin flip.
     **Skill** is how far below that coin flip we are: 0 means no better
     than guessing, higher is better. Here +0.121 means "somewhat better
     than a coin flip", not "good".
   - **Undecided vs decided states.** Once a game is already over (nobody
     has a Pokémon left on one side), predicting the winner is trivial. The
     headline Brier leaves those states out so the baseline does not get
     credit for easy questions; the number "including decided states" is
     there for completeness only.
   - **The calibration table** asks: when the predictor said "60 to 70%",
     did that side really win about 65% of the time? Each row is one band of
     predictions, with how many states fell in it (`n`), the average
     prediction, the real win rate (`observed`) and the difference (`gap`).
     A row is flagged `<-- outside tolerance` when the gap is bigger than
     the tolerance. The tolerance of 0.05 is a placeholder to show how the
     flag works; the project has not agreed a real one. Bands with fewer
     than 100 states say `(too few to judge)` and are never flagged.
   - **The pattern to notice:** in every flagged row the observed rate is
     higher than predicted, so the baseline is under-confident whenever a
     side is ahead.
   - `n` counts states, and states from the same game are not independent,
     so the real amount of evidence is closer to the number of games.
   - **`SMALL SAMPLE`** appears when a format has fewer than 500 games in
     the split (Regulation M-B does). Read every number for that format with
     that in mind.
   - **Trend** checks that the prediction goes up when the opponent loses a
     Pokémon. It is reported, not pass/fail.
   - The **POOLED** line at the very end is a secondary check only. It is
     never a headline.

4. **Numbers to expect.** On the first run, with the default settings and the
   splits from Section 10:

   | Format | States scored | Games | Brier | Skill |
   |---|---|---|---|---|
   | Regulation M-A | 161,435 | 8,694 | 0.2198 | +0.121 |
   | Regulation M-B | 7,067 | 366 | 0.2143 | +0.143 |

   The baseline is hand-written and deterministic, so with the same data and
   the same `splits.json` you should get these exact figures. If you do not,
   stop and report it rather than re-running.

5. **Leave the other options alone.** `--split test` scores the final exam;
   look at it only when asked to, never to tune anything. `--k`,
   `--tolerance` and `--min_count` change the baseline's scale and the report's
   thresholds - the defaults are the agreed ones.

---

## 12. Checking your changes before you push

Every push to GitHub runs three style and type checks (the "lint" job in
the Actions tab), and the push shows a red X if any of them fails. You can
run the same checks yourself first. They need the dev install from Section
1 (`pip install -e ".[dev]"`), which installs the exact versions GitHub
uses. Use the `python -m` form so it works even if the plain commands are
not found on your PATH:

```
python -m ruff check .
python -m ruff format --check .
python -m pyright
```

- `ruff check` looks for mistakes such as unused imports and lines over 88
  characters. A healthy run ends `All checks passed!`.
- `ruff format --check` checks the code layout. A healthy run says every
  file is "already formatted". If it lists files it "would reformat", run
  `python -m ruff format .`, then run the tests again, then commit the
  result.
- `pyright` is the type checker. The first run downloads a component and can
  take a minute. Errors that only say an import of `poke_env` or
  `imitation` "could not be resolved" mean the packages are not installed in
  your environment - they are not a problem in the code. Anything else is a
  real error.

Then run `python -m pytest` (Section 4) as usual.

---

## 13. Timers: how long each effect lasts

Three commands, all from the repo folder. The Showdown submodule must be
built (the `dist` folder exists) and Node must be installed.

**Rebuild the duration table** (`docs/DURATIONS.md`). A test fails if this file
is out of date, so run it whenever the Showdown submodule or `wpa/durations.py`
changes:

```
python -m wpa.durations --out docs/DURATIONS.md
```

**Check the table against the battle logs.** This reads every game, so it
takes a long time on one machine (the full corpus is about 89,000 games). To
try it quickly, add `--shard 0/8`, which reads every eighth game:

```
python -m wpa.timers --shard 0/8 --markdown timers-check.md
```

A healthy run ends with `wrote timers-check.md`. Open the file: the
"Unexplained" column should be a fraction of a percent for nearly every row.
The full result from 27 Oct 2026 is `docs/DURATIONS-VALIDATION.md`.

**Write the timer side file** that training will read. One line per game, with
the timers in force at each turn, built from start turns and the duration table
only (nothing from the future):

```
python -m wpa.timers --timers-out timers.jsonl.gz
```

A healthy run ends `wrote 88905 games to timers.jsonl.gz` (the number is how
many games are in `battle_logs`). The file is about 6.5 MB. Like `splits.json`,
it is generated, so do not commit it. It holds the timers at the start of every
turn and at every decision point each player has in `wpa_states/`.

**Check that the timers line up with the stored states.** This reads one game
in 100 from the logs and compares them with the files in `wpa_states/`:

```
python -m wpa.timer_join --one-in 100
```

A healthy run says `aligned ... of ... state files (100.00%)` for each format,
and the `unexplained` figure on every effect line is `0.0%`. Anything else,
stop and report it. Expect several minutes: it reads every log file once.

**Write the team-sheet side file** (Week 5): every game's two open team sheets,
used for the model's team features. About a minute:

```
python -m wpa.team_sheets --out sheets.jsonl.gz
```

It prints, per format, how many teams have Tailwind, Trick Room, each weather
and so on, then `wrote 88905 games to sheets.jsonl.gz`. Like the timer file, it
is generated and not committed.

---

## 14. The win probability model (Week 5)

This builds the learned model (v1) and grades it against the Week 4 baseline
(v0). Everything is per format. It needs `wpa_states/`, `splits.json`
(Section 10), `timers.jsonl.gz` and `sheets.jsonl.gz` (Section 13), Node and the
built Showdown submodule.

1. **Install the model library** (once):
   ```
   python -m pip install -e ".[model]"
   python -m pytest tests\test_gbm.py tests\test_model.py tests\test_evaluate.py
   ```
   The last line should say `passed` with nothing failed.

2. **Build the feature table.** One row per decision point. It is split into 64
   parts so a run can stop and restart. On the development machine it took about
   an hour; more workers is faster if your computer has the cores:
   ```
   python -m wpa.features --shards 64 --workers 4
   ```
   Each part prints a line such as
   `shard 0: {'games': 1394, 'files': 2788, 'misaligned': 0, ...}`.
   `misaligned` should be 0 or close to it (4 files in the whole corpus on 30 Oct).
   The result is the `features` folder (about 60 MB). It is generated, not
   committed.

3. **Train.** The four settings in the fixed grid are tried, the validation split
   chooses the number of rounds. The `--sample 0.2` option trains Reg M-A on 20%
   of its sets; leave it out to use all of them (better, slower):
   ```
   python -m wpa.evaluate train --format regmb
   python -m wpa.evaluate train --format regma --sample 0.2
   python -m wpa.evaluate select --format regmb
   python -m wpa.evaluate select --format regma
   ```
   If a run prints `not finished ... run the same command again`, do exactly
   that: it carries on where it stopped. `select` prints which setting won and
   whether the model was recalibrated.

4. **Ablation** (which feature groups earn their place), then the report:
   ```
   python -m wpa.evaluate ablation --format regmb
   python -m wpa.evaluate ablation --format regma --sample 0.2
   python -m wpa.evaluate report
   ```
   The report is also saved as `models\report.txt`. Each line is a Brier with a
   95% interval in brackets. The interval comes from resampling whole sets, so it
   is honest about how much evidence there is. `minus v0` below zero means v1 is
   better; if its whole interval is below zero, v1 is better beyond doubt.

5. **The gate** (pass or fail on the validation split):
   ```
   python -m wpa.evaluate check
   ```
   It ends `gate: passed` or `gate: FAILED` with the reasons above it.

6. **The test split - once.** This is the final, untouched number. Run it only
   when everything above is settled; every run is logged with the date and git
   commit in `models\test_openings.json`:
   ```
   python -m wpa.evaluate final
   ```

7. **Optional comparisons:**
   ```
   python -m wpa.evaluate pooled --sample 0.2
   python -m wpa.claims
   ```
   `pooled` trains one model on both formats with a format flag and scores it on
   Reg M-B only (add `--test` to score the test split too; that counts as another
   opening). `claims` scores the expert-claim positions (report only).

---

## 15. The v2 model on our own decision table (Week 6)

v2 is built from our own decision table (`wpa/decisions.py`, see
`docs/DECISION-TABLE.md`) instead of the parser's stored states, and adds the
speed features (group F). It needs `splits.json`, the `battle_logs` folder, Node
and the built Showdown submodule, and the model library from Section 14 step 1.

1. **Split the logs into 64 parts** (once; about 90 MB, not committed):
   ```
   python -m wpa.features --split-logs logs_shards --shards 64
   ```
   It ends with a line such as `{'games': 88901, 'unassigned': ...}`.

2. **Build the v2 feature table** (about 85 MB, not committed):
   ```
   python -m wpa.features --from-logs logs_shards --out features_v2 --shards 64 --workers 4
   ```
   Each part prints `shard N: {...}`. If it stops, add `--only 20-63` (the parts
   still missing) and run it again.

3. **Train.** One command per model. `--sample 0.2` trains on 20% of the Reg M-A
   sets; that is what fits on the development machine and what the Week 6 report
   uses. Leave it out to train on everything (see step 7):
   ```
   python -m wpa.evaluate v2-train --format regma --groups ABCDEF --sample 0.2 --features features_v2 --models models_v2
   python -m wpa.evaluate v2-train --format regma --groups ABCDE --sample 0.2 --features features_v2 --models models_v2
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEF --sample 0.2 --features features_v2 --models models_v2
   python -m wpa.evaluate v2-train --format pooled --groups ABCDE --sample 0.2 --features features_v2 --models models_v2
   ```
   `pooled` is the Reg M-B model: trained on Reg M-A and Reg M-B together with a
   format flag, judged on Reg M-B only. `ABCDE` is the same model without speed,
   kept only to measure what speed adds. Each command ends
   `validation Brier 0.19.. after N rounds`. If one prints `not finished ... run
   the same command again`, do exactly that.

4. **Report and gate** (validation split):
   ```
   python -m wpa.evaluate v2-report --features features_v2 --models models_v2
   ```
   For each format: the Brier with its 95% interval, v0, `model - v0` (below zero
   means v2 is better), the calibration table, and what adding speed changes. It
   ends `gate: passed` or `gate: FAILED`. Saved as `models_v2\report.txt`.

5. **The test split - once.** Logged in `models\test_openings.json` like every
   opening:
   ```
   python -m wpa.evaluate v2-final --features features_v2 --models models_v2
   ```

6. **Expert claims** (report only, about 4 minutes):
   ```
   python -m wpa.claims_v2 scan
   python -m wpa.claims_v2 report
   ```
   Saved as `claims_v2\report.txt`. `docs/EXPERT-CLAIMS-RESULTS.md` explains it.

7. **Training Reg M-A on all of its sets (your computer).** The development machine
   does not have the memory for this: it needs about 4 GB free. Use a new models
   folder so the 20% models stay as they are:
   ```
   python -m wpa.evaluate v2-train --format regma --groups ABCDEF --features features_v2 --models models_v2_full
   python -m wpa.evaluate v2-train --format regma --groups ABCDE --features features_v2 --models models_v2_full
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEF --features features_v2 --models models_v2_full
   python -m wpa.evaluate v2-train --format pooled --groups ABCDE --features features_v2 --models models_v2_full
   python -m wpa.evaluate v2-report --features features_v2 --models models_v2_full
   ```
   Expect somewhere between 15 minutes and an hour for each training command.
   Compare its `models_v2_full\report.txt` with `models_v2\report.txt`. Do not run
   `v2-final` on it unless you decide to: it would be a fourth test opening, and
   it is logged.

---

## 16. The v3 model: damage, stat changes and spreads (Week 7)

v3 adds what the damage calculator says (group G). Speed (group F) becomes the
real stat, from each Pokemon's estimated spread. It needs everything from
Section 15, plus:

1. **Install the damage calculator** (once; it goes into `calc/node_modules`):
   ```
   npm ci --prefix calc
   ```
   Check it against Showdown's own damage code:
   ```
   python -m wpa.damage
   ```
   It ends with how many cases match. Every mismatch it lists is explained in
   `docs/DAMAGE-CALC.md`.

2. **Usage statistics** for the starting spreads. They are already in your
   `usage_stats` folder. On a new computer, download them with these two
   lines in PowerShell:
   ```
   mkdir usage_stats
   foreach ($f in "2026-04/gen9championsvgc2026regma","2026-04/gen9championsvgc2026regmabo3","2026-05/gen9championsvgc2026regma","2026-05/gen9championsvgc2026regmabo3","2026-06/gen9championsvgc2026regma","2026-06/gen9championsvgc2026regmabo3","2026-06/gen9championsvgc2026regmb","2026-06/gen9championsvgc2026regmbbo3") { $m, $n = $f.Split("/"); Invoke-WebRequest "https://www.smogon.com/stats/$m/chaos/$n-1500.json" -OutFile "usage_stats\$m-$n-1500.json" }
   ```

3. **Build the v3 feature table.** This is slow, because every game's spreads are
   worked out hit by hit. `--train-sample 0.2` takes the same 20% of Reg M-A's
   training sets as before; leave it out to build everything:
   ```
   python -m wpa.features --from-logs logs_shards --out features_v3 --groups ABCDEFG --usage usage_stats --train-sample 0.2 --shards 64 --workers 4
   ```
   Each part prints `shard N: {...}`. If it stops, add `--only 30-63` (the
   parts still missing) and run it again. `docs/DAMAGE-FEATURES.md` has the
   timings.

4. **Train.** The table is already the 20% sample, so there is no `--sample`
   here:
   ```
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFG --features features_v3 --models models_v3
   python -m wpa.evaluate v2-train --format regma --groups ABCDEF --features features_v3 --models models_v3
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFG --features features_v3 --models models_v3
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEF --features features_v3 --models models_v3
   ```
   `ABCDEF` is the same model without damage, kept to measure what damage adds.

5. **Report and gate** (validation):
   ```
   python -m wpa.evaluate v2-report --features features_v3 --models models_v3 --full ABCDEFG
   ```

6. **The test split - once, logged:**
   ```
   python -m wpa.evaluate v2-final --features features_v3 --models models_v3 --full ABCDEFG
   ```

7. **Expert claims** (report only):
   ```
   python -m wpa.claims_v2 scan --groups ABCDEFG --usage usage_stats --out claims_v3
   python -m wpa.claims_v2 report --groups ABCDEFG --out claims_v3 --model "v3 without damage=models_v3:ABCDEF" --model v3=models_v3:ABCDEFG
   ```

8. **Everything, on every training game (your computer).** The same steps
   without `--train-sample`, into new folders so the 20% results stay. Paste the
   whole block into PowerShell and leave it running; it takes hours (build time is
   in `docs/DAMAGE-FEATURES.md`, and each training command can take an hour):
   ```
   cd C:\dev\VGC_WPA\vgc-wpa
   python -m pip install -e ".[model]"
   npm ci --prefix calc
   python -m wpa.features --from-logs logs_shards --out features_v3_full --groups ABCDEFG --usage usage_stats --shards 64 --workers 4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFG --features features_v3_full --models models_v3_full
   python -m wpa.evaluate v2-train --format regma --groups ABCDEF --features features_v3_full --models models_v3_full
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFG --features features_v3_full --models models_v3_full
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEF --features features_v3_full --models models_v3_full
   python -m wpa.evaluate v2-report --features features_v3_full --models models_v3_full --full ABCDEFG
   ```
   If the build stops part-way, run its line again with `--only` and the parts
   still missing (e.g. `--only 40-63`), then carry on with the training lines.
   The result is `models_v3_full\report.txt`. Do not run `v2-final` on it: that
   would be another test opening.

---

## 17. The v4 model: who was brought, Bo3 memory, this turn, the whole board (Week 8)

v4 adds three feature groups:
- **H:** what each side can do this turn;
- **I:** the likely back;
- **J:** damage across the whole board.

It also remembers a Bo3 set from game to game, and Reg M-B gets a one-number
correction learned from its training sets. It needs everything from Section 16.

1. **Shard the logs by set** (once; a set's games together and in order):
   ```
   python -m wpa.features --split-logs logs_sets --shards 64
   ```

2. **Fit the bring model** (which four each player brought; about 5 minutes):
   ```
   python -m wpa.bring
   ```
   It prints how it does against a uniform guess and saves
   `models_v4\bring.json` and `models_v4\bring.txt`.

3. **Build the v4 feature table** (about as slow as v3):
   ```
   python -m wpa.features --from-logs logs_sets --out features_v4 --groups ABCDEFGHIJ --usage usage_stats --bring models_v4/bring.json --train-sample 0.2 --shards 64 --workers 4
   ```

4. **Train.** First the headline models, then Reg M-B's correction, then the
   models the comparisons need:
   ```
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGHIJ --features features_v4 --models models_v4
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFGHIJ --features features_v4 --models models_v4
   python -m wpa.evaluate v2-crossfit --format pooled --groups ABCDEFGHIJ --features features_v4 --models models_v4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFG --features features_v4 --models models_v4
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFG --features features_v4 --models models_v4
   ```
   `v2-crossfit` trains the pooled model five more times, so it is the slowest
   step. It ends with `Reg M-B temperature 0.xx from N training sets`.

5. **Report and gate** (validation):
   ```
   python -m wpa.evaluate v2-report --features features_v4 --models models_v4 --full ABCDEFGHIJ --base ABCDEFG
   ```

6. **Blank sheets** (report only; `docs/BLANK-SHEETS.md`). The opponent's sheet
   is blanked and ours stays whole, as in a game without open team sheets. The
   two sides of a row then know different things, so the model is trained
   **one-sided** (`--one-sided`):
   ```
   python -m wpa.features --from-logs logs_shards --out features_v4_blank --groups ABCDEFGHIJ --usage usage_stats --bring models_v4/bring.json --blank --train-sample 0.2 --shards 64 --workers 4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGHIJ --features features_v4_blank --models models_v4_public --one-sided
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFGHIJ --features features_v4_blank --models models_v4_public --one-sided
   python -m wpa.evaluate v2-report --features features_v4_blank --models models_v4_public --full ABCDEFGHIJ
   ```
   The report says "one-sided" next to each format. This build is fast (under a
   minute a shard), because spreads come from the statistics alone.

   **Optional: both sheets blanked**, as someone watching a replay without
   either sheet would see it. Both sides know the same kind of thing, so the
   usual symmetric model is right:
   ```
   python -m wpa.features --from-logs logs_shards --out features_v4_spect --groups ABCDEFGHIJ --usage usage_stats --bring models_v4/bring.json --blank-both --train-sample 0.2 --shards 64 --workers 4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGHIJ --features features_v4_spect --models models_v4_spect
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFGHIJ --features features_v4_spect --models models_v4_spect
   python -m wpa.evaluate v2-report --features features_v4_spect --models models_v4_spect --full ABCDEFGHIJ
   ```

   **What each addition is worth** (paired, on validation). This needs the models
   trained without one group each, v3 from Section 16, and the blank-sheet models:
   ```
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGIJ --features features_v4 --models models_v4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGHJ --features features_v4 --models models_v4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGHI --features features_v4 --models models_v4
   python -m wpa.evaluate v2-compare --features features_v4 --models models_v4 --full ABCDEFGHIJ --others ABCDEFG ABCDEFGIJ ABCDEFGHJ ABCDEFGHI ABCDEFG@features_v3@models_v3 ABCDEFGHIJ@features_v4_blank@models_v4_public ABCDEFGHIJ@features_v4_spect@models_v4_spect
   ```
   The results are saved in `models_v4\compare.txt`. A model that has not been
   trained is skipped.

7. **The test split** is opened only if you agree; every opening is logged:
   ```
   python -m wpa.evaluate v2-final --features features_v4 --models models_v4 --full ABCDEFGHIJ
   ```

8. **Expert claims** (report only):
   ```
   python -m wpa.claims_v2 scan --groups ABCDEFGHIJ --usage usage_stats --bring models_v4/bring.json --out claims_v4
   python -m wpa.claims_v2 report --groups ABCDEFGHIJ --out claims_v4 --model "v3 groups=models_v4:ABCDEFG" --model v4=models_v4:ABCDEFGHIJ
   ```

9. **On every training game (your computer):** steps 3 to 5 without
   `--train-sample 0.2`, with `features_v4_full` and `models_v4_full` in place of
   `features_v4` and `models_v4`.

---

## 18. Week 9: the choices, the opponent's likely reply, what can happen, decision versus luck

This week adds the pieces that look inside a turn:
- **the choices on offer** at each decision point (`wpa.choices`);
- **what can happen** when both sides' choices play out, every damage roll,
  critical hit, miss and Speed tie with its chance (`wpa.resolver`);
- **the opponent's likely reply**, learned from the training games
  (`wpa.policy`);
- **decision versus luck**: each turn's swing split into your decision, their
  decision and the dice (`wpa.attribution`, DEFINITIONS §3), with cost against
  the best choice and against the average choice beside it (§4).

It needs everything from Section 17, including `models_v4_full` and
`models_v4\bring.json`. The resolver reads each move's facts from
`build\moves_regma.json` and `build\moves_regmb.json`, which are already in
`build`. Without them, leave `--moves-dir build` off each command below and the
facts are read from Showdown instead (a little slower to start).

1. **The opponent choice model** (about 15 minutes):
   ```
   python -m wpa.policy --moves-dir build
   ```
   It prints, per format, how it does against a uniform guess on the validation
   games, and saves `models_v4\policy.json` and `models_v4\policy.txt`. (A copy
   made here is already in `models_v4`; this remakes it on your computer.)

2. **The opponent model's sharpness** (about an hour; your decisions of 6 Nov).
   One setting that gives the opponent model's likeliest replies more of the
   chance, in the same order. It is measured on training sets, and you chose 4:
   ```
   python -m wpa.attribution --fit-sharpness --sharpness 4 --models models_v4_full --moves-dir build --sets 10 10 --workers 6
   ```
   It prints "your decision" on average for each setting, and saves 4 in
   `models_v4\policy.json` (the curve goes in `models_v4\policy_sharpness.txt`).
   Without `--sharpness 4` it would save the setting closest to zero instead.
   Step 1 resets the setting to 1, so after step 1 always run this step again.
   **The copy already in `models_v4` has 4: you do not need this step now.**

3. **Decision versus luck on the validation sample** (overnight; 300 Reg M-A sets
   and all 199 Reg M-B sets, the same sets every run):
   ```
   python -m wpa.attribution --models models_v4_full --moves-dir build --workers 6 --alternatives-every 3 --out reports/attribution_week9.jsonl
   ```
   - `--workers 6` uses six of your eight cores. Use fewer if the computer is
     needed for something else.
   - `--alternatives-every 3` works out cost against the best and the average
     choice in every third game; it is what makes a turn slow (about five times
     slower). `--alternatives-every 1` does it everywhere.
   - It can be stopped (Ctrl+C) and run again with the same command: games
     already done are skipped.

   At the end it prints the summary and saves it as
   `reports\attribution_week9.txt`. To see the summary of what is done so far:
   ```
   python -m wpa.attribution --report --out reports/attribution_week9.jsonl
   ```

4. **Blank sheets with team preview** (report only; replaces Section 17 step 6's
   blank build). The opponent's six species are known, as team preview shows
   them; their items, abilities, moves and spreads stay hidden until revealed.
   New folders, so Week 8's blank models stay for comparison:
   ```
   python -m wpa.features --from-logs logs_shards --out features_v4_preview --groups ABCDEFGHIJ --usage usage_stats --bring models_v4/bring.json --blank --train-sample 0.2 --shards 64 --workers 4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGHIJ --features features_v4_preview --models models_v4_preview --one-sided
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFGHIJ --features features_v4_preview --models models_v4_preview --one-sided
   python -m wpa.evaluate v2-report --features features_v4_preview --models models_v4_preview --full ABCDEFGHIJ
   ```

5. **How much win probability wobbles** (DEFINITIONS §10.2; several hours a
   format). Three models retrained on resamples of the training sets:
   ```
   python -m wpa.wobble --features features_v4 --models models_v4 --groups ABCDEFGHIJ --format regma --resamples 3 --out wobble_v4
   python -m wpa.wobble --features features_v4 --models models_v4 --groups ABCDEFGHIJ --format pooled --resamples 3 --out wobble_v4
   ```
   Each prints the median and 90th percentile wobble in points, against the
   0.5-point threshold, and saves it in `wobble_v4`.

---

## 19. Week 10: the biggest swings made right, the averaged model, forced switches

This week fixes what put the wrong turns at the top of Week 9's list (Perish
Song, Last Respects, Rage Fist, Supreme Overlord), and makes the win probability
an average of 10 models (DEFINITIONS §10.2, revision 9). Two of the fixes change
the feature table, so it is built again first. It needs everything from
Sections 17 and 18.

1. **Build the full table again, with the fixes** (about 2½ hours at 4 workers,
   as in Section 17). A new folder, so the old table stays:
   ```
   python -m wpa.features --from-logs logs_sets --out features_v4b_full --groups ABCDEFGHIJ --usage usage_stats --bring models_v4/bring.json --shards 64 --workers 4
   ```

2. **Train the 10 models for each format** (each one is a full training, like
   Section 17's; the first one prints how long it took). Reg M-A first, then the
   pooled model for Reg M-B:
   ```
   python -m wpa.ensemble train --features features_v4b_full --models models_v4_avg --format regma
   python -m wpa.ensemble train --features features_v4b_full --models models_v4_avg --format pooled
   ```
   Each prints a line per model, such as `regma member 1 of 10: validation
   Brier 0.18xx after N rounds, H hours`. They can be stopped (Ctrl+C) and run
   again with the same command: finished models are kept, and the one in
   progress carries on from its last save. Spreading them over several nights
   is fine.

3. **Put the average together and check it** (minutes):
   ```
   python -m wpa.ensemble finish --features features_v4b_full --models models_v4_avg --base models_v4_full
   ```
   For each format it prints the validation score, the comparison with
   `models_v4_full` (negative is better), and the averaged model's own noise
   against the 3-point threshold. It ends with `Gate: passed` or the bins that
   failed, and saves it all in `models_v4_avg\report.txt`. A line starting
   `BLOCKER` means the noise is over the threshold: stop there and send it to me.

4. **The forced-switch model** (optional; about an hour). Which Pokemon a
   player sends in after a faint, learned from the training games. A copy made
   here is already in `models_v4\replace.json`; this remakes it on your
   computer:
   ```
   python -m wpa.replace_model
   ```
   It prints, per format, how it does against a uniform guess over the Pokemon
   that could come in, and saves `models_v4\replace.json` and `replace.txt`.

5. **Decision versus luck again, with everything** (overnight; the same 300
   Reg M-A and 199 Reg M-B sets as Week 9). Needs step 3's `Gate: passed`:
   ```
   python -m wpa.attribution --models models_v4_avg --moves-dir build --workers 6 --alternatives-every 3 --out reports/attribution_week10.jsonl
   ```
   - It now splits forced switches too, and checks that each game's swings
     add up to its result.
   - Each decision point values at most 4,000 boards; over that, boards are
     grouped on a coarser hit-point grid (nothing is dropped). `--budget 0`
     turns this off.
   - As in Section 18, Ctrl+C stops it and the same command carries on.

   At the end it prints the summary and saves it as
   `reports\attribution_week10.txt`. Send me that file.


## 20. Week 11: your choice and the position, team preview, Speed order

This week splits "your decision" into **your choice** (against the typical
choice) and **the position** (DEFINITIONS §3, revision 10), scores **team
preview's leads**, branches on **Speed order** where the spreads are not settled,
and follows the **Champions rules** for paralysis, sleep, freeze, confusion,
charging moves and Encore. It needs everything from Section 19, including
`models_v4_avg`.

1. **The lead model** (optional; about 10 minutes). Which two each player leads
   with, learned from the training games, using the set's previous game. A copy
   made here is already in `models_v4\leads.json`; this remakes it on your
   computer:
   ```
   python -m wpa.lead_model
   ```
   It prints, per format, how it does against a uniform guess over the 15 pairs,
   and saves `models_v4\leads.json` and `leads.txt`.

2. **Decision versus luck again** (about 1½ to 2 times Week 10's run: one long
   night, or two; the same 300 Reg M-A and 199 Reg M-B sets):
   ```
   python -m wpa.attribution --models models_v4_avg --moves-dir build --workers 6 --alternatives-every 3 --out reports/attribution_week11.jsonl
   ```
   - The summary now leads with **your choice** and shows **the position**
     beside it, and has a section for team preview.
   - As before, Ctrl+C stops it and the same command carries on where it
     stopped, so it can run over two nights.

   At the end it prints the summary and saves it as
   `reports\attribution_week11.txt`. Send me that file.

---

## 21. Your own games: the replay report

Paste a Showdown replay link and get **your biggest win-probability swings in
that game**, each split as DEFINITIONS §3 says (your choice, the position,
their decision, the dice), with what happened and, where your choice was not
the best of your likely choices, the best one named. It uses the same models
and settings as Section 20's run, so it needs everything from Sections 19
and 20.

1. **One game** (about two minutes; a long game, a few):
   ```
   python -m wpa.replay https://replay.pokemonshowdown.com/gen9championsvgc2026regma-2605147085 --player "your Showdown name"
   ```
   It prints the report and saves it in `reports\replays\`.

2. **A best-of-three:** give the games' links in order, game 1 first:
   ```
   python -m wpa.replay LINK1 LINK2 LINK3 --player "your Showdown name"
   ```
   Games 2 and 3 then use what game 1 showed (DEFINITIONS §11.3). The report
   starts with one line per game. The games are analysed side by side (three
   at once; add `--workers 1` for one at a time).

3. **The same game again** shows at once: the analysis is saved.
   - `--top 10` shows ten swings instead of five.
   - `--player` with the other player's name shows their side.
   - `--fresh` analyses the game again (after a change to the models or the
     code).

4. **A private replay, or no internet:** open the replay in your browser, save
   the page (Ctrl+S), and give the saved file instead of the link:
   ```
   python -m wpa.replay "C:\Users\you\Downloads\replay.html" --player "your Showdown name"
   ```

5. **A game without team sheets, or read as if it had none** (Week 12; needs
   Section 23 step 3's model):
   ```
   python -m wpa.replay LINK --player "your Showdown name" --team my_team.txt
   ```
   - `my_team.txt` is your team as Showdown exports it (Teambuilder, then
     Import/Export), saved as a text file.
   - Their sets are guessed from the usage statistics and what the game shows:
     a move used, an item shown, an ability announced. The report says so at
     the top. Team preview and forced switches are not split.
   - To read a game that shows the sheets as if it had not, add `--hidden`
     (no `--team` needed). It is saved apart from the usual reading.

**What the report shows**
- Your win probability at team preview and at the start of each turn.
- **Over the game:** how your choices, their decisions, the dice and the
  positions add up to the game's result.
- **Team preview:** the two you led, against the typical leads and the best
  leads (named when yours were not the best).
- **Your biggest swings**, biggest first. For each: the moves both sides made,
  what fainted, the luck the log shows (critical hits, misses, full paralysis,
  a burn from a move's added effect, and the like), your choice against the
  typical choice and against the best, and the best choice when yours was not.
- **Your costliest choices:** where the best of your likely choices was worth
  the most more than yours.

**Limits**
- Champions VGC 2026 Reg M-A and Reg M-B only; for another format it says so
  and stops.
- A game without open team sheets needs your team paste (`--team`, step 5).
- "The best" is the best of your 10 likeliest choices against the opponent's
  likely replies, by the model. It is a coaching number, not a solver's answer.

**The end-to-end check** (M7's test; about ten minutes, so only when asked):
```
$env:WPA_SLOW=1; python -m pytest tests/test_replay_e2e.py; Remove-Item Env:WPA_SLOW
```

---

## 22. Week 12: the resolver check

The resolver plays out each turn from the choices both players made. This check
measures how often it does that **in full** (no rule it models only in part) and
how often **the board that happened is among its boards**. It uses the same 892
validation games every time: every game of the brief's 300 Reg M-A and 199
Reg M-B sets, listed in `data\resolver_check_games.json`. It needs no model
and never reads the test split.

1. **Today's code** (13 minutes on 2 workers; quicker with the 6 it uses by
   default):
   ```
   python -m wpa.resolver_check
   ```
   The run is named after the current commit, plus "-modified" if the code has
   changes not yet committed.

2. **An earlier commit's code, on the same games** (about the same time):
   ```
   python -m wpa.resolver_check --code 9e9ef90
   ```
   It copies that commit's code into `build\code-9e9ef90` and runs it there.
   Your working copy is not touched.

3. **The table only:**
   ```
   python -m wpa.resolver_check --report
   ```
   Each run is a column, oldest first. The table is saved as
   `reports\resolver_check\summary.txt`.

- Ctrl+C stops a run; the same command carries on where it stopped.
- `--max-games 20` is a quick trial on 20 games.
- `--fresh` starts a run over.
- `--spread-hits` runs it with Task 4's spread method (Section 23). The run's
  column is named with "-spread-hits".
- Since Week 13 every hit is weighed over the likely spreads (Section 26), and
  the run's column is named with "-spread-damage". `--no-spread-damage` runs it
  without. An earlier commit's code that does not have it runs as it was.

**What the table shows, per format**
- **Fully modelled:** the share of turns where nothing happened that the
  resolver models only in part.
- **Board found:** the share where one of its boards matches what happened:
  the same Pokemon knocked out, and every HP within 6 points.
- **Both:** the share of turns with both.
- **Turns with a knock-out:** the same three shares for these turns alone.
- **Not found:** the misses, split in two:
  - a knock-out differs on every board;
  - only HP differs, with the median gap. Most of these are spreads the
    resolver does not branch on (Task 4).
- **Left out:** turns it does not check, such as a game lost on the timer.
- **Boards per turn** and **resolver time per turn:** what it costs.
- **Partly modelled, turns by reason:** what is left to model, with each run's
  count.
- **Clean hits** (Week 13): a Pokemon hit by one move and nothing else that
  turn (no other HP change, critical hit, item or ability; no weather), on
  turns whose choices the log shows whole. Single-target and spread moves
  apart, then real damage over the resolver's estimate: the median (1.00 is
  right on), and the shares where the estimate is too high or too low by
  over 10%.

---

## 23. Week 12: the stronger opponent model, the sample again, hidden sheets

Steps 1 and 2 are the week's run; steps 3 and 4 check the analysis with the
opponent's sheet hidden (Task 5), as in a game without open team sheets.

This week's run adds two things to Section 20's:
- **Task 4's spread method** (`--spread-hits`): a hit branches on the target's
  likely spreads where one of them would change whether it is knocked out.
- **Task 3's stronger opponent model, measured only:** each likely choice is
  also weighed by how good it is for the one choosing. Its one setting, the
  strength, is learned on training games. The analysis itself still uses the
  model of DEFINITIONS revision 10 (strength 0) until you approve a change.

It needs everything from Section 20, including `models_v4_avg`. Do step 1
first: step 2 uses what it learns.

1. **Learn the strength** (about half an hour to an hour; training games of 40
   Reg M-A and 30 Reg M-B sets, never validation or test):
   ```
   python -m wpa.attribution --fit-strength --spread-hits --models models_v4_avg --moves-dir build --workers 6 --sets 40 30
   ```
   - It counts the games as it goes (115 in all: 59 Reg M-A, 56 Reg M-B).
   - Ctrl+C stops it; the same command carries on where it stopped.
   - At the end it prints the strength per format and saves
     `models_v4\strength.txt` (and `strength.json`, which step 2 reads).
     Send me `strength.txt`.

2. **Decision versus luck again** (Task 6; the same 300 Reg M-A and 199 Reg M-B
   sets as Week 11, the averaged model, sharpness 4; about as long as Week 11's
   run, one long night or two):
   ```
   python -m wpa.attribution --models models_v4_avg --moves-dir build --workers 6 --alternatives-every 3 --spread-hits --measure-strengths 0 fitted --out reports/attribution_week12.jsonl
   ```
   - The summary is laid out as Week 11's. A new section, "the opponent
     model's strength", shows the split at strength 0 and at the learned one,
     side by side.
   - If step 1 has not finished, it stops at once and says so.
   - Ctrl+C stops it and the same command carries on, so it can run over two
     nights.

   At the end it prints the summary and saves it as
   `reports\attribution_week12.txt`. Send me that file.

3. **The model trained with the opponent's sheet blanked** (Task 5; about 1½ to
   2½ hours: the table, then two trainings; after step 2, so they do not share
   the computer). Team preview's six species are known; their items,
   abilities, moves and spreads stay hidden until the game shows them. It is
   Section 18 step 4's build; skip the first command if `features_v4_preview`
   is already there:
   ```
   python -m wpa.features --from-logs logs_shards --out features_v4_preview --groups ABCDEFGHIJ --usage usage_stats --bring models_v4/bring.json --blank --train-sample 0.2 --shards 64 --workers 4
   python -m wpa.evaluate v2-train --format regma --groups ABCDEFGHIJ --features features_v4_preview --models models_v4_preview --one-sided
   python -m wpa.evaluate v2-train --format pooled --groups ABCDEFGHIJ --features features_v4_preview --models models_v4_preview --one-sided
   python -m wpa.evaluate v2-report --features features_v4_preview --models models_v4_preview --full ABCDEFGHIJ
   ```
   Send me `models_v4_preview\report.txt`.

4. **The check with the opponent's sheet hidden** (Task 5; about 4 to 5 hours;
   after step 3). The first 100 Reg M-A and 60 Reg M-B games of step 2's
   sample, analysed twice with today's code: once with both sheets, to compare
   with, and once with each player's turns analysed from what that player knew
   (their own sheet, and the opponent's believed from the usage statistics and
   what the game had shown). Step 2's own records are not compared: it ran
   before the week's last fixes and revision 11.
   ```
   python -m wpa.attribution --models models_v4_avg --moves-dir build --workers 6 --alternatives 0 --spread-hits --max-games 100 60 --out reports/attribution_whole160.jsonl
   python -m wpa.attribution --models models_v4_avg --moves-dir build --workers 6 --alternatives 0 --spread-hits --hidden-sets --max-games 100 60 --out reports/attribution_hidden.jsonl
   python -m wpa.sheet_check --whole reports/attribution_whole160.jsonl
   ```
   The last command sets each turn of the two runs side by side and prints how
   far each part of the split moves, and how often the board that happened is
   found, with the sheet hidden. It saves `reports\sheet_check.txt`.
   - Or double-click `build\w12-next\step4.cmd`: it runs the three in order,
     after step 3 has finished, and writes `build\w12-next\step4.log`.
   - If step 3 has not finished, the second command stops at once and says so.
   - Ctrl+C stops it; the same command carries on.

---

**The opponent model's strength (DEFINITIONS revision 11, 13 Nov 2026).** Every
run now uses the strength learned on training games (`--strength fitted`, the
default; it reads `models_v4\strength.json`), and so do the replay report and
the advice. `--strength 0` gives revision 10's model. A replay analysed before
revision 11 is analysed again the next time you ask for it.

## 24. Advice at a turn's start (worked ahead, Week 12)

The first step toward advice during a match. Give a game and a turn: it ranks
your likely choices by your win chance against their likely replies, valued as
the analysis values them, as if that turn had not been played yet.

```
python -m wpa.advise LINK --player "your Showdown name" --turn 3
```
- It takes about half a minute.
- Without `--turn`, it advises on the last turn the log reaches: a game so far,
  saved as a file.
- A game without team sheets: add `--team my_team.txt` (Section 21, step 5),
  or leave it out with `my_team.txt` in this folder (Section 25).
  `--hidden` reads their sheet as hidden.
- `--top 10` shows ten choices instead of five.

**Team preview: which four to pick.** From the app, type their six species as
team preview shows them, with your team paste. It answers as the app asks:
four Pokemon in the order to pick them, the first two leading.
```
python -m wpa.advise --vs "Incineroar, Sneasler, Floette, Garchomp, Kingambit, Basculegion" --team my_team.txt --format regma
```
- Names in any case; a name that fits only one species the format uses is
  that one ("Floette" is Floette-Eternal). A typo is refused with the nearest
  names.
- Their sheet is hidden, as in the app, so it needs Section 23 step 3's model.
- Each pair of your leads is valued at turn 1's start, after both sides' leads
  come in, against their likely leads (the lead model).
- The back two with each pair are the two players most often bring with those
  leads (the bring model), not ranked. On the 892 validation games of the
  resolver check, the model's win chance moved 6 to 8 points between fours with
  the same leads, but for the four actually brought it predicted the result no
  better than for the others.
- It takes about a second once loaded.
- For a game already played: the replay link with `--preview` (and `--player`)
  ranks the leads only.
- **While you play, game after game:** `--session` loads once (about 20
  seconds), then answers each team preview in about a second. Type their six
  species when it asks; `q` stops it.
  ```
  python -m wpa.advise --session --team my_team.txt --format regma
  ```

**A forced switch: who to send in after a knock-out.** Add `--switch`: the
switch after the turn `--turn` names (or, for a game so far, after the last
turn it reaches):
```
python -m wpa.advise LINK --player "your Showdown name" --switch --turn 4
```
Each Pokemon you could send in is valued at the next turn's start, after both
sides' newcomers come in, against theirs when they have a forced switch too.

**What it shows**
- Your win chance now, and after a typical choice: what players typically
  choose here. Playing the turn out moves everyone's chance, whatever you choose
  (the position, DEFINITIONS §3), so each choice is shown against the typical one.
- Your likely choices, best first: your win chance after the turn, how much
  better or worse than a typical choice, and how often players make that choice.
- Their likeliest replies, with the model's chances.

**Limits**
- A turn's start, team preview and a forced switch. At team preview the back
  two are the usual ones, not the model's pick.
- It does not read the board off your phone yet.
- "The best" is the best of your 10 likeliest choices against the replies the
  model expects: a coaching number, not a solver's answer.

## 25. Your team (worked ahead, Week 13)

Save your team once and the tool uses it everywhere.

1. **Save it as `my_team.txt` in this folder** (the repo), as Showdown exports
   it (Teambuilder, then Import/Export), nicknames included. It is never
   committed (`.gitignore`).
2. **Check it against the app's Stats screen:**
   ```
   python -m wpa.team_check --format regmb
   ```
   - One line per Pokemon: its six stats at level 50, from its stat points and
     nature. They should match the app's Stats screen.
   - It flags more than 66 stat points in all, or more than 32 in one stat.
   - `--format regma` checks against Reg M-A's statistics instead.
   - A paste somewhere else: `python -m wpa.team_check other_team.txt`.
3. **Then leave out `--team`:** the advice (`--vs`, `--session`) and the replay
   report (a game without team sheets) use `my_team.txt` when it is in this
   folder. `--team other_team.txt` still uses that paste instead.

**What changes in the advice**
- Your Pokemon go by their nicknames (End Game, Mia).
- When your team has a Pokemon the format's statistics have not seen, or have
  seen on under 1% of teams, it says so at the top: the numbers for those are
  rough. A species counts its Mega forms (Raichu-Mega-X is a Raichu).

## 26. Week 13: damage over the spreads players run, and the rules added

**Every hit is weighed over the spreads players run** (on by default since
your decision of 14 Nov). A hit's damage is averaged over the attacker's and
the target's likely spreads (each with at least 10% of the belief, three at
most), not only the likeliest. It costs about twice the resolver's time per
turn. To run without it, add `--no-spread-damage` to `python -m
wpa.attribution` or `python -m wpa.resolver_check`. The advice and the replay
report always use it.

**Rules added** (each from the log onto the board, and played out):
- Abilities that change hands: Skill Swap, Entrainment, Simple Beam.
- Gravity, Imprison, Curse, Stockpile, Salt Cure, Heal Block (and Psychic
  Noise), Power Swap, Destiny Bond, Magic Powder, Focus Energy, Tidy Up.
- Hazards: Stealth Rock, Spikes, Toxic Spikes and Sticky Web, on whoever comes
  in (the board keeps them; Heavy-Duty Boots stop them).
- Sitrus Berry after any damage; Life Dew heals the ally too; Leech Seed heals
  whoever stands in the seeder's place.
- A Mega Evolution shows in the log even when the move does not; weather ends
  before its damage on its last turn.
- Sinistcha-Masterpiece and Maushold-Four take their species' spreads and sets.
- Ally Switch: the two change places, so a move aimed at one's place lands on
  the other (a third of the time when used the turn before).
- Cute Charm: a contact hit can infatuate the attacker (30%, opposite genders,
  as team preview shows them); an infatuated Pokemon cannot move half the
  time, until the one that caused it leaves.
- Magic Bounce: a status move aimed at its holder, or hazards at its side, go
  back to the user; a bounced Parting Shot switches the holder out.
- Transform (Imposter): Ditto copies the foe opposite, its stats but HP, form,
  ability, moves and stat stages, and keeps its own item. Its choices are the
  copied moves. The board says which place each Pokemon on the field is in.


## 27. Week 14: Reg M-C, and the steps for any new regulation

**What changed.** Reg M-C is a third format (DEFINITIONS revision 12). Its
rules come from a second copy of Showdown's code, `pokemon-showdown-mc`
(Showdown's own, 13 Nov 2026). Showdown's current code no longer has M-A's
rules, so M-A and M-B keep the June copy and their numbers don't move.

**1. The second copy of Showdown's code** (once on each computer; a few
minutes). From the repo root:
```
git submodule update --init pokemon-showdown-mc
cd pokemon-showdown-mc
npm ci
node build
cd ..
python scripts\check_pins.py
```
The last line should say `OK` for both copies (and poke-env).
If `npm ci` stops with no message in PowerShell, run the same lines in
Command Prompt instead (Start, type `cmd`); on your computer that worked on
14 Nov, with Node 26.

**2. The Reg M-C games and statistics** (about 9 hours for 60,000 games; it
can run overnight; stopping it is safe, and running it again carries on):
```
python -m wpa.fetch_replays
python -m wpa.fetch_replays --finish
python -m wpa.fetch_replays --usage 2026-09 2026-10
```
The games go to `battle_logs_mc\`, the statistics to `usage_stats\`. Only
best-of-three games are taken: each shows both team sheets.

**3. Parse, split and shard them** (about an hour):
```
python -m wpa.reparse --battle_logs_dir battle_logs_mc --num_workers 6
python -m wpa.splits --add-format regmc --into splits.json
python -m wpa.features --split-logs logs_mc --logs battle_logs_mc --shards 16
```
The second line adds M-C's train, validation and test games to `splits.json`
and checks that no M-A or M-B game moved before it writes.

**4. The resolver check on Reg M-C** (about 40 minutes for all three formats):
```
python -m wpa.resolver_check --add-sample regmc 300 --logs logs_mc
python -m wpa.resolver_check --spread-hits
python -m wpa.resolver_check --report
```
The first line adds 300 M-C validation sets to the check's sample, once.
Since 15 Nov the check keeps up to 3,000 boards a turn (your decision; it was
300): on the busiest turns, 300 merged boards so coarsely that half of all HP
misses were the cap, not the rules. `--cap 300` gives the old way. The advice
and the replay report still keep 300, for speed.
`build\w14\mc.cmd` does steps 3 and 4 in one go.

**Rules added this week** (each in every format where it can happen):
- Terrain Seeds; the abilities that take in a move (Volt Absorb, Water
  Absorb, Earth Eater, Sap Sipper, Motor Drive and the like); the abilities a
  damaging hit sets off (Justified, Thermal Exchange, Stamina, Weak Armor and
  the like, Seed Sower); Moxie; the abilities that keep a status off.
- Air Balloon, Red Card, Normal Gem, Leek; Eject Button's switch-in from the
  forced-switch model.
- Meteor Assault's recharge, Glaive Rush, Revival Blessing, Milk Drink on an
  ally, Court Change.
- Emergency Exit (Golisopod, on 13% of M-C teams): it switches out once a hit
  or the end of the turn takes it to half or less; Flash Fire's boost;
  Stakeout; Liquid Ooze; Guard Dog; Harvest; an ally's Steely Spirit; and
  Dragon Tail's drag (missing before, in every format).

**For the next regulation** (M-D, say), the same steps with its names:
1. **Pin a copy of Showdown that has it:** `git submodule add --depth 1
   https://github.com/smogon/pokemon-showdown.git pokemon-showdown-md`, its
   commit in `docs/PINNED-VERSIONS.md` and in `SHOWDOWN_COPIES` in
   `scripts\check_pins.py`; then step 1 above in its folder.
2. **A DEFINITIONS §15 revision** for the new format, approved before the code.
3. **The configuration:** two lines in `LOG_NAMES` (`wpa\formats.py`), one
   each in `FORMAT_MODS` and `FORMAT_COPIES` (`wpa\durations.py`); then
   `python -m wpa.durations --out docs\DURATIONS.md`.
4. **Steps 2 to 4** with `--format gen9championsvgc2026regmdbo3`,
   `--add-format regmd`, `--add-sample regmd 300` and their own folders.
5. **The resolver:** the rules the regulation adds, each with a test first;
   the resolver check marks what is left.
6. **The models** (Week 15 adds this part of the runbook).


## 28. Week 15: Reg M-C's own models, and every choice compared

**What changed.**
- **Every choice is compared** (DEFINITIONS revision 13, your decision of
  15 Nov). The replay report and the analysis now compare your choice with
  every play the rules allow, not just the 10 players usually make. The live
  advice does the same.
  - A quick first pass values every play against the opponent's 3 likeliest
    replies. Then the best 12, with the usual 10, are valued in full.
  - `--exact-best` values every play in full instead. It is slower and is
    there for checking.
  - `--alternatives 10` gives the old way.
- **Reg M-C has its own models,** fitted on its games alone: the bring,
  choice, lead and forced-switch models in `models_v4\regmc\`, and the win
  model in `models_v4_avg\regmc\`. Reg M-A's and M-B's models are not touched.
  The tool picks each game's format's own models by itself.

**The runs** (about 12 hours; `build\w15\w15_run.cmd` does them all, into
`build\w15\w15.log`). Its window shows each step as it starts, and a second
window follows the log as it grows; close that one when the runs finish. For the next regulation, the same commands with its
names (M-D: `logs_md`, `regmd`, `models_v4\regmd`):
```
python -m wpa.bring --logs logs_mc --out models_v4\regmc\bring.json
python -m wpa.features --from-logs logs_mc --out features_v4b_mc --groups ABCDEFGHIJ --usage usage_stats --bring models_v4\regmc\bring.json --shards 16 --workers 6
python -m wpa.ensemble train --features features_v4b_mc --models models_v4_avg --format regmc
python -m wpa.ensemble finish --features features_v4b_mc --models models_v4_avg --formats regmc
python -m wpa.policy --logs logs_mc --bring models_v4\regmc\bring.json --formats regmc --games 2000 --val-games 1000 --out models_v4\regmc\policy.json
python -m wpa.lead_model --logs logs_mc --out models_v4\regmc\leads.json
python -m wpa.replace_model --logs logs_mc --bring models_v4\regmc\bring.json --formats regmc --games 2000 --val-games 1000 --out models_v4\regmc\replace.json
python -m wpa.features --from-logs logs_mc --out features_v4_preview_mc --groups ABCDEFGHIJ --usage usage_stats --bring models_v4\regmc\bring.json --blank --train-sample 0.2 --shards 16 --workers 6
python -m wpa.evaluate v2-train --format regmc --groups ABCDEFGHIJ --features features_v4_preview_mc --models models_v4_preview --one-sided
python -m wpa.evaluate v2-report --formats regmc --features features_v4_preview_mc --models models_v4_preview --full ABCDEFGHIJ
python -m wpa.attribution --fit-strength --spread-hits --models models_v4_avg --moves-dir build --workers 6 --logs logs_mc --formats regmc --sets 40 --strength-samples reports\strength_samples_mc.jsonl --strength-out models_v4\regmc\strength.json
```
- **The reports to send me:** `models_v4_avg\report_regmc.txt` (the win model's
  gate) and `models_v4\regmc\*.txt` (the other models against a uniform guess).
- **The strength:** the last command measures Reg M-C's own strength into its own
  file. Since DEFINITIONS revision 14 (16 Nov) that file is the one Reg M-C's
  games use (9.6); Reg M-A and M-B keep `models_v4\strength.json` (6.55).
- **Two checks on the corpus** (Week 15 Task 4, about an hour): whether the
  busiest accounts shape the models, and the scores by rating band. It keeps the
  models it trains in `--work`, so a rerun carries on.
```
python -m wpa.corpus_checks --raw battle_logs_mc\logs_gen9championsvgc2026regmcbo3.jsonl --logs logs_mc --features features_v4b_mc --format regmc --policy models_v4\regmc\policy.json --bring models_v4\regmc\bring.json --work build\w15\checks --out reports\corpus_checks_mc.txt
```
- **The strength by rating** (your direction of 16 Nov; in use since
  DEFINITIONS revision 15, 17 Nov; about 9 hours): 150 training games in each
  rating band, the strength fitted by the rating of the player choosing, into
  its own file. The analysis, the replay report and the advice use its line for
  every player whose rating the log shows.
```
python -m wpa.attribution --fit-strength --spread-hits --models models_v4_avg --moves-dir build --workers 6 --logs logs_mc --formats regmc --rating-bands 150 --strength-samples reports\strength_samples_mc_rating.jsonl --strength-out models_v4\regmc\strength_by_rating.json
```
- **The test split, opened once** (your approval of 16 Nov; the sixth opening,
  logged in `models\test_openings.json`): every model in use for the format,
  with the gate's checks, into `reports\test_regmc.txt`. Try it first with
  `--try-on-validation`, which opens nothing. It refuses to run without
  `--po-approved`.
```
python -m wpa.final_test --format regmc --po-approved "16 Nov 2026" --try-on-validation --out reports\test_regmc_trial.txt
python -m wpa.final_test --format regmc --po-approved "16 Nov 2026" --out reports\test_regmc.txt
```

## 29. Week 16: the bot plays on the local server

**What it is.** The engine as a player (`wpa\bot.py`): it plays whole Reg M-C
games on a Showdown server on its own, inside Showdown's clock (90 seconds for
team preview, at most 55 a turn, 7 minutes in all).
- **Team preview:** the advice's four and leads. It denies open team sheets,
  so the opponent's sets are believed from the usage statistics and what the
  game shows. Its own sets, stat points included, it knows.
- **Each turn:** the best play by win chance, searched the likeliest plays
  first. The search stops when the turn's time is up and plays the best it
  has: a sixth of the clock left, never over 45 seconds.
- **Each forced switch:** the advice's newcomer.
- **Only legal choices:** each choice is looked up among those Showdown's own
  request allows. One it cannot find is replaced by a legal choice at random,
  and the reason is kept. If the advice fails, a legal choice is sent and the
  failure kept: it never stalls.

**The week's runs** (about 14 hours; `build\w16\w16_bot.cmd` does them all,
into `build\w16\w16.log`). Close any other Showdown server window first:
the script starts the Reg M-C server in its own window, and a second window
follows the log. By hand, the steps are these.

**Step 1: start the Reg M-C server** in its own window, and leave it running.
Only one server can use port 8000.
```
cd pokemon-showdown-mc
node pokemon-showdown start --no-security 8000
```
The matches stop with a plain message if no server answers, or if the one
that does has no Reg M-C.

**Step 2: the matches,** in a second window, from the project folder.
```
python -m wpa.matches --make-pool build\w15\team_pool_raw.json
python -m wpa.matches --vs random --untimed --games 12 --workers 6
python -m wpa.matches --vs random --games 200 --workers 6
python -m wpa.matches --vs strongest --games 200 --workers 6
python -m wpa.matches --vs typical --games 200 --workers 4
python -m wpa.matches --vs engine0 --games 200 --workers 3
```
- The first command makes the pool: the 40 commonest teams of training games
  rated 1500 and up, each Pokemon with the stat points the statistics make
  likeliest for its nature (`reports\bot\pool_regmc.json`).
- The second measures the full advice with the clock off (Task 2's "measure
  first"): 12 games, the bot taking as long as it needs.
- Then 200 games against each opponent: random choices, the strongest move,
  the choice model (as people typically play), and the engine at strength 0.
  Both sides draw from the pool, and every pairing is played from both sides.
- Each worker plays one game at a time, with Showdown's clock on. Each game is
  a few minutes: against random about 3 hours on 6 workers. The engine
  opponents think too, so they use fewer workers and run overnight.
- A stopped run carries on where it was: run the same command again.

**Step 3: the results.**
```
python -m wpa.matches --vs random --summary
```
It prints the win rate with its 95% interval, and the counts the gate asks
for: crashes, illegal choices (Showdown refused a choice), timeouts (a choice
over the turn's limit, or a game lost on time). Also how often the clock
stopped the search, the seconds a turn, and the bot's own win chance against
the results (its calibration on these games). Each game's row, with every
choice, is in `reports\bot\<opponent>\part-*.jsonl`; each game's log, with
both teams exactly, in `battle_logs_bot\<opponent>\`.

**Step 4: the resolver check on the bot's games** (under an hour). Every set
is known exactly there, so an HP miss is a rules gap, not a guessed spread.
```
python -m wpa.matches --vs random --for-resolver-check
python -m wpa.resolver_check --logs reports\bot\random\resolver\shards --sample reports\bot\random\resolver\resolver_sample.json --out-dir reports\bot\random\resolver\check
```
The first command packs the kept games and prints the second.

**Play the bot yourself.** Double-click `build\w16\play_bot.cmd` (it starts
the Reg M-C server if none is running), or by hand:
```
python -m wpa.play
```
- Wait for "Ready", then open http://localhost:8000 in your browser. It opens
  Showdown's own page, connected to the server on your computer. Pick any name
  (no password is needed there).
- Challenge "WPA Bot" to [Gen 9 Champions] VGC 2026 Reg M-C with your team.
  The bot denies open team sheets and thinks up to 45 seconds a turn. Type
  `/timer on` in the battle for Showdown's clock.
- It plays a team from the pool at random each game; `--team 5` keeps it to
  the pool's fifth team. The window says which team it has.
- Each game is kept in `battle_logs_bot\you\`, with the bot's own sheet.
  Close the window to stop.

## 30. Week 17: on time every turn, the shortcuts, PP, team preview

**What changed.**
- **On time every turn.** The search looks at the clock between pairs, so a
  turn takes about 36 seconds and never more than 45. With nothing valued
  yet, the bot plays the likeliest play. If the advice has not answered 50
  seconds into a turn, a legal choice is sent anyway ("Answered by the hard
  limit" in the summary). A choice for a request that has passed is never
  sent ("Dropped, their request passed"), so one late turn cannot put the bot
  out of step.
- **Shortcuts** (`wpa\shortcuts.py`). Fake Out and First Impression after a
  Pokemon's first turn out are left out of the bot's search, for both sides.
  Tailwind when the other side has one Pokemon left is valued last, and
  loses a near tie (within a point of win chance) to any other play. The
  other plays that rarely make sense (an attack into one's own partner,
  status into a target that has one, Tailwind while one's own is up, a
  weather move in that weather) are valued last only with `--value-last`.
  `--no-shortcuts` turns them all off. The summary counts each.
- **PP.** Each move's PP is counted; a move with none left is not offered,
  and Encore fails on it. Champions gives Protect 8 PP.
- **Team preview.** The back two are chosen against the opponent's six,
  from `models_v4\<format>\bring_pairs.json` when the format has one. To
  make it (under a minute):
```
python -m wpa.bring --matchup --logs logs_mc --format regmc --out models_v4\regmc\bring_pairs.json
```
- **A charge that goes off at once** (Electro Shot in rain) no longer leaves
  the Pokemon "charging".
- **Two places to fill and one Pokemon left:** the first place gets it.

**The gate run** (`build\w17\w17_gate2.cmd`, then `w17_gate3.cmd`): the
tests first, then the Showdown server, then 200 games against each
opponent, into `reports\bot_w17\` and `battle_logs_bot\w17\`. Run the tests
before the server starts: with a server up, the live-battle tests wait on
it. The scripts check port 8000 and stop if a server is still open.
```
python -m wpa.matches --vs random --games 200 --workers 6 --out reports\bot_w17 --logs battle_logs_bot\w17
python -m wpa.matches --vs random --summary --out reports\bot_w17 --logs battle_logs_bot\w17
```
`--vs nocuts` plays the bot against itself without the shortcuts (both
sides think, so use 3 workers).

**Your games as tests** (`tests\test_po_games.py`, about a minute): the
turns you named that the engine must get right, from two of your games
(your name taken out). The turn-1 Fake Out case is marked as expected to
fail until the opponent model's Fake Out reading is fixed.

---

## 31. Week 18: choosing the bot's team, the choice model's ridge, and damage

**Choosing the team** (Phase 4; on Reg M-C now as a dry run). Each candidate
is one run: the bot always plays the pool's team N, and the engine itself
plays the other side (the same strength, so the team is what differs),
against each of the pool's 40 teams in turn. 80 games is each team twice.
The table ranks the candidates by win rate, with 95% intervals.
```
python -m wpa.matches --vs engine --team 14 --games 80 --workers 3 --out reports\team_w18 --logs battle_logs_bot\w18
python -m wpa.matches --vs engine --table --out reports\team_w18
```
`build\w18\w18_teams.cmd` runs the tests, starts the server and plays the
eight candidates (pool teams 14, 40, 12, 31, 28, 11, 2 and 3), about 1.7
hours each; it is safe to stop and run again. `build\w18\w18_night2.cmd` is
the second round: the top four, 200 games each (about 4.3 hours a team). `--vs engine --team N
--summary` gives one candidate's full summary. For another regulation, add
`--format regmd` (with that regulation's server, pool and models).
`build\w18\team_candidates.py` lists the pool's teams by how often 1500+
players won with them.

**A Pokemon that must recharge** (after Hyper Beam) now has one choice, the
recharge, as Showdown allows; the search no longer spends its time on moves
it cannot make.

**The bot against itself with an earlier choice model.** `--vs before` plays
the same engine with the format's choice model and strength from `--before`
(default `models_v4\regmc_w17_backup`, kept before this week's refit), on the
same pairings as Week 17's head-to-head:
```
python -m wpa.matches --vs before --games 200 --workers 3 --out reports\bot_w18 --logs battle_logs_bot\w18
```
`build\w18\w18_vs_before.cmd` runs it (about 4 hours).

**The choice model's ridge.** The choice model is fitted with its own ridge,
1e-4 (`python -m wpa.policy --l2`, the default); 0.01 for every choice pulled
a rare play's weight (Fake Out on a first turn out) towards zero. Refit, then
measure the strength again with it, as `build\w18\w18_choice.cmd` does; today's
files are kept in `models_v4\regmc_w17_backup` first, so going back is a copy.

**Unchanged by these, but worth knowing:**
- the advice's search stops inside one pair of plays when its time is up, and
  values boards in parts of 256, so the hard limit is rarely needed;
- boards merged on the 5% grid keep the chance-weighted mean of their hit
  points (they kept the first board's, which read hits low);
- CI on GitHub builds the Champions Showdown (Node 22) before the tests, and
  tests that need scikit-learn skip on Python 3.10.

## 32. Week 19: ladder mode (the trial, then the pilot)

**The trial on your computer's server** (no account, no password). Start the
Reg M-C server as in Section 29, step 1, then:
```
python -m wpa.ladder --server local --games 20
```
The bot ("WPA Ladder") searches the local ladder with the pool's team 40; a
sparring partner ("WPA Sparring", the strongest move, the pool's teams in
turn) searches it too, so the server pairs them. Games and the summary go to
`reports\ladder_trial_regmc`. `build\w19\w19_trial.cmd` does all of it.

**The password file** (once, before the first real game). In a Command
Prompt:
```
notepad %USERPROFILE%\showdown_password.txt
```
or in PowerShell (which does not read `%USERPROFILE%`):
```
notepad "$env:USERPROFILE\showdown_password.txt"
```
Notepad asks to create the file: yes. Type chasemunk's password on the first
line, save, close. The bot reads it and never prints it; it refuses a file
inside the repo, and `.gitignore` lists the name too. To change the password,
edit the file; to stop using it, delete it.

**The pilot on Showdown** (as chasemunk; another account: `--name`):
```
python -m wpa.ladder --server showdown --games 50
```
It logs in, searches the Reg M-C ladder, plays one game at a time on
Showdown's timer (denying open team sheets), and stops after 50 games, or at
the first crash, refused choice or timeout, or if no game starts within 15
minutes (`--search-minutes`). Each game is kept in `reports\pilot_regmc`:
`games.jsonl` (result, opponent, rating before and after, the bot's decisions
and time) and `logs\` (each game with the bot's own sheet, for the replay
report). `summary.txt` covers every game so far.

**Stopping and carrying on.** Close the window to stop at once (a game in
progress is lost on time, and not kept). Running the same command again
carries on: the numbering continues and the summary covers both runs. For
another regulation, add `--format regmd` (its folder is `reports\pilot_regmd`);
for another team, `--team N`.

**Choices counted as replaced** no longer include the last Pokemon left filling
one of two empty places (the other place can only pass).

## 33. Week 19: the bot looking ahead in the endgame

With two or fewer Pokemon left on each side, `--ahead N` has the bot play the
boards after this turn out before valuing them (off unless asked):
- `--ahead 1`: each side plays its strongest attack, turn after turn, until
  one side is out (the race). About a second a turn.
- `--ahead 2`: first a turn of every play against every reply, then the race.
  Much slower; the clock cuts it short where it runs out.
A play that only protects no longer wins a near-tie (within a point) against
another play: putting the end off earns nothing.

It works the same in the local runs and on the ladder:
```
python -m wpa.matches --vs engine --team 40 --games 200 --ahead 1
python -m wpa.ladder --server showdown --games 50 --ahead 1
```
The local run's folder ends in `-ahead1`. `build\w19\w19_ahead.cmd` runs
the measuring run: team 40, 200 games, the same opponents in the same order
as Week 18's team run (115 of 200 without it).

Since 29 Nov the look-ahead starts only on a turn that begins with two or
fewer Pokemon a side (the first run raced boards from turn 3 on and starved
the search: 68 of 200), and each side's strongest attack comes from the
damage numbers, not from working out every pair of plays.

**Two turns (`--two-turns`, off unless asked; the PO, 29 Nov).** On every
turn, a third of the time is kept back: after the search, the bot's three
best plays, each against the opponent's two likeliest replies, are valued by
playing the next turn out too (a few of each side's strongest plays, and a
Protect, from the likeliest boards), the win model after, and ranked again.
```
python -m wpa.matches --vs engine --team 40 --games 200 --mega-four --lead-turns --two-turns
python -m wpa.ladder --server showdown --games 50 --mega-four --two-turns
```
The local run's folder ends in `-two`.

---

## 34. Week 19: a knock-out before the foe moves is valued first

Nothing to switch on. When the clock is on (the local runs and the ladder),
before the search starts the bot looks, from the damage alone, for plays
that take a foe out before it can act: its hits that land first (a priority
move like Sucker Punch, or a faster attacker), at their accuracy, against
what the opponent is likely to do (a Protect or a switch spoils it). Plays
with an even chance or better are valued before the rest, up to 8, so the
clock cannot cut them. The look takes well under a second.

The measuring run is the Week 18 team run again (115 of 200 without it):
`build\w19\w19_ko.cmd` (team 40, 200 games, `reports\team_w19_ko`).

---

## 35. Week 19: the opponent book

On Showdown the bot keeps a book of the players it meets: for each, what
their Pokemon have shown (moves, items, abilities), the leads they opened
with, and a Choice item where one move all game, game after game, or moving
before a faster Pokemon says so. Against a player in the book, their own
sets come first when the bot guesses what it cannot see; the ladder's usage
fills the rest. Nothing to switch on: `python -m wpa.ladder --server
showdown` reads `reports\opponent_book_regmc.json` (made from the pilot's
games the first time) and adds each game it plays. `--no-book` plays without
it.

To see what the book knows about a player:
```
python -m wpa.book show Bowish44832
```
To rebuild it from the kept games, or to check its guesses (each game
against a player met before, guessed from the games before it):
```
python -m wpa.book build --logs reports/pilot_regmc/logs
python -m wpa.book check --logs reports/pilot_regmc/logs
```

---

## 36. Week 19: team preview (leads played out, a Mega in the four, mixed leads)

On Showdown the bot now values its leads by playing turn 1 out: its leads,
best ranked at the board before anyone moves first, as many as the time
allows, each against the opponent's two likeliest leads (one, when the
opponent book says they nearly always open with it),
from the board after both sides come in (Intimidate, the weather), our
likeliest plays against their likeliest replies. About 35 seconds of the
preview's 45. `--no-lead-turns` picks as before; in the local runs it is
`--lead-turns`, off unless asked.

Two more switches, off unless asked, for the local runs and the ladder:
- `--mega-four`: when the four the bot picks has no Mega, the likelier of
  its Megas (Salamence before Froslass for team 40) takes the place of the
  less likely of the back two.
- `--mix-leads`: leads valued within a point of the best are chosen between
  at random, so a player met again cannot count on one lead.
```
python -m wpa.matches --vs engine --team 40 --games 200 --mega-four --lead-turns
python -m wpa.ladder --server showdown --games 50 --mega-four
```
The local run's folder ends in `-mega`, `-mix`, `-leads`. On the ladder,
`summary.txt` ends with the bot's record by lead and by four.

## 37. Week 19: the bot on several cores

The bot thought on one of the computer's 8 cores. With `--cores 6` it keeps
six worker processes, each with the engine loaded once (about a minute at
the start), and a turn's pairs of plays (ours against a reply) are worked
out on all six at once. The values are the ones one core gives; only more
of them fit in the 45 seconds. Off unless asked, for the local runs and
the ladder:
```
python -m wpa.ladder --server showdown --games 50 --mega-four --cores 6
python -m wpa.matches --vs engine --team 40 --games 200 --workers 1 --cores 6
```
The local run's folder ends in `-cores6`. Give the local runs fewer
`--workers` (games at once) with it: each game's bot now uses seven
processes, and its opponent still one.

What it gave (30 Nov, team 40, 200 games each against the engine, two games
at once with 3 workers a game): 134 wins against 129 on one core, about half
as many plays again valued in a turn (55 against 38), twice as many on turn 1.
The two-turn look on the workers (`--two-turns --cores 3`): 128, so it stays
off. On your laptop six workers work the pairs out about 2.2 times as fast as
one core. The pilot runs with `--cores 6` from 1 December
(`build\w19\w19_pilot.cmd`).

To measure what it gains on your computer (nothing else running, plugged
in): the pilot's turns searched in 45 seconds each, on one core and then
on six, about 20 minutes:
```
python -m wpa.cores --workers 6
```
It prints, for each turn, how many plays were valued against every reply,
and the totals, and writes `reports/cores_measure.json`.

## 38. Week 19: the data for a network that ranks the plays (Task 10)

In a game the bot values its plays in an order (those that knock a foe out
first, then the likeliest), and when the clock stops it the rest are never
valued. A network is to put the plays that come out best first. Its data is
positions from the bot's own games, each valued with no clock (every play
against their likeliest replies, the best against every reply), kept with
where each play stood in the bot's order:
```
python -m wpa.rankdata gather --logs reports\pilot_regmc\logs battle_logs_bot\w19_cores --hours 4 --cores 6
python -m wpa.rankdata measure
```
`gather` adds to `reports\rank_data\plays.jsonl` and carries on where it
stopped; a position taking over 15 minutes is left out. `measure` says how
often the bot's order has the best play among its first 1, 3, 5, 12 and 22,
and what valuing only those would lose: the mark a network has to beat.
`build\w19\w19_rankdata.cmd` runs both (4 hours).

## 39. Week 20: the ranker (Task 5)

The ranker learns from section 38's positions which play comes out best:
what each play is (its chance among players' choices, its chance of a
knock-out before the foe moves, the foes' hit points it takes, what the
Pokemon it Protects or switches out stands to lose, whether its attackers
move first, where it stood in the bot's order), against which play was best
with no clock. Three steps, a minute or two each:
```
python -m wpa.ranker features
python -m wpa.ranker measure
python -m wpa.ranker fit
```
`features` reads `reports\rank_data\plays.jsonl` and writes
`reports\rank_data\features.jsonl` (carrying on where it stopped; after
`gather` adds positions, run it again). `measure` splits the games into five
groups and ranks each group with a ranker fitted on the other four, so every
number is on games the ranker never saw; it prints, beside the bot's own
order, how often the best play is among the first 1, 3, 5, 12 and 22, and
what valuing only those would lose. `fit` trains on every position and saves
`models_v4\regmc\ranker.pkl`, which the bot uses with `--ranker`:
```
python -m wpa.matches --vs engine --team 40 --games 200 --workers 2 --cores 3 --mega-four --lead-turns --ranker --out reports\team_w20_ranker --logs battle_logs_bot\w20_ranker
```
and on the ladder, `--ranker` beside `--cores 6`. The local run's folder ends
in `-ranker`; its number to beat is section 37's run on 3 cores (134 of 200). Without the saved ranker the bot
stops at once and says which commands to run. The ranker changes only the
order the bot values its plays in; every play is still there.

## 40. Week 20: Reg M-D's damage calculator, and Commander

**Why a second calculator.** The damage calculator's release the engine is
pinned to (`@smogon/calc` 0.12.0, in `calc\`) has none of M-D's Pokemon,
items or moves. The calculator's own code added them on 4 Dec, not yet
released. `damage-calc-md` is that code, pinned by your decision of 4 Dec and
used for M-D's games only: every other format keeps 0.12.0, so its damage
does not move. The engine picks the calculator by each game's format by
itself. Build it once on this computer (a few minutes):
```
git submodule update --init damage-calc-md
cd damage-calc-md\calc
npm ci --ignore-scripts --no-audit --no-fund
npx tsc -p .
cd ..\..
python scripts\check_pins.py
```
`check_pins.py` checks its commit with the copies of Showdown's code. Against
Showdown's own M-D damage, on 600 matchups from M-D games, it gave the same 16
rolls in 584. The rest are cases the check counts apart: a Fire move into
Flash Fire, which does nothing in the game; Slow Start; Analytic; Beat Up.

**Commander** (Task 2): Tatsugiri beside Dondozo goes inside it. The engine
now follows it from the log and in its model of a turn:
- inside, Tatsugiri does nothing and cannot be hit (spread moves miss it; a
  move aimed at it goes to the other foe);
- Dondozo gets +2 in every stat and neither can switch or be forced out;
- Order Up raises Dondozo by Tatsugiri's form (Attack; Droopy, Defense;
  Stretchy, Speed);
- when Dondozo faints, Tatsugiri comes out at once.

**What the calculator does by itself** (8 Dec). Two of the engine's damage
errors were things the calculator already does, done a second time by the
engine. Both calculators add Electro Shot's and Meteor Beam's +1 Special
Attack themselves; the engine now leaves it to them (it had expected a third
more damage than Showdown dealt). And the calculator guesses the turn's order
from Speed and doubles Payback's power when the user moves last; the engine
now gives Payback its power from the turn's real order and asks again at half
when the calculator doubles it. With both teams' sheets known (the bot's own
games), all 345 clean hits in round one's games then fell inside the engine's
range of rolls.

**Rules modelled since** (8 Dec; before, the engine knew only part of them):
Analytic and Payback from the turn's real order (who has still to move), Beat
Up (one hit for each able Pokemon on the user's side, its power from each
one's Attack), Acupressure, Pain Split, Healing Wish, Rest (asleep for two
turns, awake on the third), Doodle, Defog, and a move aimed at a Pokemon that
used Ally Switch. On 101 games where these came up, the board that happened
was found in 88.8% of turns (82.6% before). Still partly modelled, a turn or
two each in that sample: Mean Look, Endure, Spite, Dragon Cheer, Wish, Power
Trick, Sparkling Aria, and Instruct when it repeats last turn's move.

**M-D's games through the engine** (runbook section 27, steps 3 and 4, with
M-D's names; about 2 hours):
```
python -m wpa.reparse --battle_logs_dir battle_logs_md --num_workers 6
python -m wpa.splits --add-format regmd --into splits.json
python -m wpa.features --split-logs logs_md --logs battle_logs_md --shards 16
python -m wpa.resolver_check --add-sample regmd 300 --logs logs_md
python -m wpa.resolver_check --report
```
M-D's monthly usage statistics come out in January. Until then, M-D's games
start from Reg M-C's latest month on file (October 2026), and Pokemon new in
M-D from the default for their base stats (your decision of 4 Dec;
`docs\SPREADS.md`).

**M-D's own models** (section 28's runs with M-D's names; about 12 hours,
`build\w20\w20_fits.cmd` does them all, into `build\w20\fits.log`):
```
python -m wpa.bring --logs logs_md --out models_v4\regmd\bring.json
python -m wpa.features --from-logs logs_md --out features_v4b_md --groups ABCDEFGHIJ --usage usage_stats --bring models_v4\regmd\bring.json --shards 16 --workers 6
python -m wpa.ensemble train --features features_v4b_md --models models_v4_avg --format regmd
python -m wpa.ensemble finish --features features_v4b_md --models models_v4_avg --formats regmd
python -m wpa.policy --logs logs_md --bring models_v4\regmd\bring.json --formats regmd --games 2000 --val-games 1000 --out models_v4\regmd\policy.json
python -m wpa.lead_model --logs logs_md --out models_v4\regmd\leads.json
python -m wpa.replace_model --logs logs_md --bring models_v4\regmd\bring.json --formats regmd --games 2000 --val-games 1000 --out models_v4\regmd\replace.json
python -m wpa.features --from-logs logs_md --out features_v4_preview_md --groups ABCDEFGHIJ --usage usage_stats --bring models_v4\regmd\bring.json --blank --train-sample 0.2 --shards 16 --workers 6
python -m wpa.evaluate v2-train --format regmd --groups ABCDEFGHIJ --features features_v4_preview_md --models models_v4_preview --one-sided
python -m wpa.evaluate v2-report --formats regmd --features features_v4_preview_md --models models_v4_preview --full ABCDEFGHIJ
python -m wpa.attribution --fit-strength --spread-hits --models models_v4_avg --moves-dir build --workers 6 --logs logs_md --formats regmd --sets 40 --strength-samples reports\strength_samples_md.jsonl --strength-out models_v4\regmd\strength.json
python -m wpa.corpus_checks --raw battle_logs_md\logs_gen9championsvgc2026regmdbo3.jsonl --logs logs_md --features features_v4b_md --format regmd --policy models_v4\regmd\policy.json --bring models_v4\regmd\bring.json --work build\w20\checks --out reports\corpus_checks_md.txt
python -m wpa.attribution --fit-strength --spread-hits --models models_v4_avg --moves-dir build --workers 6 --logs logs_md --formats regmd --rating-bands 150 --strength-samples reports\strength_samples_md_rating.jsonl --strength-out models_v4\regmd\strength_by_rating.json
```
The test split stays closed (`wpa.final_test` only with your approval).

## 41. Week 20: the bot's team on Reg M-D, and the pilot there

**The pool** (Task 3): the commonest teams of players rated 1300 or more in
M-D's training games (your choice of 6 Dec: at 1500 or more there were only
19 sides, as the ladder is young), each with the stat points players most
often run:
```
python -m wpa.team_pool --logs logs_md --min-rating 1300 --top 40 --out build\w20\team_pool_raw_md.json
python -m wpa.matches --format regmd --make-pool build\w20\team_pool_raw_md.json --pool reports\bot\pool_regmd.json
```
`wpa.team_pool` also prints how many training sides each rating cutoff gives.

**The team choice** (section 31's tool on M-D, the M-D server on port 8000):
round one plays each of the pool's 8 commonest teams 80 games against the
engine with the pool's teams; round two plays round one's best four 200
games each. For one team:
```
python -m wpa.matches --format regmd --pool reports\bot\pool_regmd.json --vs engine --team 1 --games 80 --workers 2 --cores 3 --mega-four --lead-turns --out reports\team_w20_md_r1 --logs battle_logs_bot\w20_md_r1
```
and the table, best first:
```
python -m wpa.matches --format regmd --pool reports\bot\pool_regmd.json --vs engine --table --out reports\team_w20_md_r1
```
`build\w20\w20_teams2.cmd` does both rounds (about two days), picking round
two's four with `build\w20\top_teams.py`. The first try
(`reports\team_w20_md`) is not used: Reg M-D was missing from team preview's
list of formats, so every game's preview failed and both sides brought their
first four as listed. The table now also finds run folders named with the
bot's settings (`engine-team3-mega-leads-cores3`); before, it said "No
candidate's games yet".

**The pilot on M-D** (Task 4), as in section 32 with M-D's names:
```
python -m wpa.ladder --server showdown --name chasemunk --format regmd --team N --games 50 --mega-four --cores 6
```
Its folder is `reports\pilot_regmd`, and its opponent book
`reports\opponent_book_regmd.json` starts empty. `build\w20\w20_pilot.cmd`
waits for the team choice, adds the fixes since (patches 0016 to 0019: the
Fake Out fix below, this section, and section 40's damage and rules), runs
the tests, takes round two's best team, plays 3 games on your own M-D ladder
through the same code, then 50 on Showdown's. Round two's best was team 5
(Froslass, Heatran, Primarina, Rillaboom, Salamence, Sneasler: 142 of 200);
its first 50 games on Showdown's ladder won 31 (9 Dec).

**A loss through the replay report** (section 21), from the game's kept log:
```
python -m wpa.replay reports\pilot_regmd\logs\GAME.log --player chasemunk
```
where `GAME.log` is the file named with the game's number in
`reports\pilot_regmd\logs`.

**Fake Out after a flinch** (found in round one): a Pokemon that flinched,
slept or was otherwise stopped from moving has had its first turn, as
Showdown counts the try, so the Champions rules take Fake Out and First
Impression off its choices. The engine now reads it so. If the engine's best
play still has an action Showdown does not offer, the bot sends the engine's
next best play that Showdown does, instead of a random choice for that
place.

## 42. Week 20: Perish Trap (the M-D pilot's losses)

One player, SilverGale24, won 7 of the pilot's 19 losses with Perish Trap:
Mega Gengar (Shadow Tag: ours cannot switch while it is on the field) and
Politoed, both with Perish Song (everything that hears it faints three turns
later unless it switches out). The bot led Rillaboom and Sneasler all 8
times; neither can touch Gengar, a Ghost. `claude/PERISH-TRAP-LESSONS.md` in
the project has how the strategy is played and beaten. Two changes (your yes,
10 Dec):

**The search's timers from the turn as played.** When the bot values the
boards a turn can end on, the timers on each Pokemon came from the turn's
start, counted down: a Pokemon that switched out still carried its Perish
Song count, and a song sung that turn did not count. Now a Pokemon's own
timers (Perish Song, Taunt, Encore, Disable, Yawn, Heal Block, binding
moves) leave with it, and the Perish Song counts are the turn's own. Wish
and Future Sight stay on their place. The models are not retrained.

**Not a lead that lost twice to the same player.** The opponent book now
keeps, for each player, each lead of ours against them and how many of
those games we won. In team preview against a player in the book, a lead
that has lost to them at least twice, and won fewer games than it lost, is
left out while another lead is there to choose. The decision record's note
says so. A book saved before 10 Dec has no record; build it again from the
pilot's games (about a minute):
```
python -m wpa.book build --format regmd --logs reports\pilot_regmd\logs --book build\w20\book_md_new.json
move /y build\w20\book_md_new.json reports\opponent_book_regmd.json
python -m wpa.book show SilverGale24 --format regmd
```

**Measuring it** against SilverGale24's team (its sets as the games showed
them; the stat points players most often run) in
`reports\bot\pool_regmd_perish.json`: team 1 is our team 5, team 2 is
theirs, played by the engine with the new timers. `--against 2` makes the
opponent play team 2 every game; `--old-timers` gives the bot the timers as
before, for the "before" run. The "after" run also brings an anti-Perish lead
(your call, 10 Dec): `--fixed-preview 1346` fixes the bot's team preview in
Showdown's team order, Froslass (a Ghost: it cannot be trapped) and Heatran
(Steel: Gengar's Sludge Bomb does nothing to it) in front, Rillaboom and
Sneasler behind, the same four the bot chose itself. So "after" measures the
new timers and the lead together:
```
python -m wpa.matches --format regmd --pool reports\bot\pool_regmd_perish.json --vs engine --team 1 --against 2 --games 200 --workers 2 --cores 3 --mega-four --lead-turns --old-timers --out reports\perish_w20 --logs battle_logs_bot\perish_w20
python -m wpa.matches --format regmd --pool reports\bot\pool_regmd_perish.json --vs engine --team 1 --against 2 --games 200 --workers 2 --cores 3 --mega-four --lead-turns --fixed-preview 1346 --out reports\perish_w20 --logs battle_logs_bot\perish_w20
```
Each run's summary: the same line with `--summary`. `build\w20\w20_perish2.cmd`
does it all (about 14 hours; it replaces `w20_perish.cmd`, whose "before" run
it carries on). The lead rule needs the book, so it shows on
the ladder, not in these local games.

## 43. Week 20: the Charizard losses (turn 1, and M-D's new Pokemon)

The pilot lost 3 of its 9 games against Mega Charizard Y.
`claude/CHARIZARD-LOSSES.md` in the project has the review. Three changes
(your yes, 10 Dec):

**M-D's new Pokemon in the statistics.** M-D's games start from M-C's
October statistics until M-D's own come out (your call, 4 Dec), but 22 of
M-D's 23 new Pokemon are not in them, so the engine knew none of their moves
or items until the game showed them. `usage_stats\2026-11-gen9championsvgc2026regmd-1500.json`
is M-C's October file exactly as it is, with the 44 Pokemon forms it cannot
answer for added from what M-D's 3,446 training games showed. The test split
is not read. The added Pokemon have no spreads, so they keep the default
stat points, and every other Pokemon keeps M-C's. M-D's own statistics,
when they come (a `2026-12` file or later), take over by themselves. To make
the file again:
```
python -m wpa.gap_sets --format regmd --base usage_stats\2026-10-gen9championsvgc2026regmc-1500.json --logs battle_logs_md\logs_gen9championsvgc2026regmd.jsonl battle_logs_md\logs_gen9championsvgc2026regmdbo3.jsonl --out usage_stats\2026-11-gen9championsvgc2026regmd-1500.json
```
It should print `3446 training games; 44 Pokemon added`. To go back to M-C's
file alone, delete that one file.

**Turn 1's order.** Within its 45 seconds the bot values plays one at a
time. The plays that might knock a foe out before it moves went first, all
of them; against Charizard those were about ten times slower to work out
than a plain play, and the time ran out after two. The likely plays were
also taken "likeliest first" by their weight in the search's short list,
where a random draw from the rest weighs more than any real play when the
chances are spread thin. Now the knock-out tries take turns with the
likeliest plays by their own chance: a try, the likeliest play, the next
try, the next likeliest. Showdown allows at most 55 seconds a turn, so the
time itself stays.

**A quicker board fingerprint.** Merging identical boards takes a
fingerprint of each one. Most Pokemon have none of the rarer details, so
their part comes from a ready template. The fingerprint, and so every board
and chance, is exactly what it was; resolving is 10 to 30% quicker.

---

## 44. Week 20: the scripted Perish player, and the bot back in step

**The scripted Perish player** (your call, 12 Dec: "Scripted Perish player
first"). `--vs perish` in local games plays SilverGale24's team as he did:
Gengar and Incineroar lead; with no song running, Gengar Mega Evolves and
sings; Fake Out on the bigger threat (never a Ghost); Protect while our
count runs and we can't leave; switch out at its own count of 1. Its first
200 games against the bot (12 to 13 Dec): the bot won 165 (82%), where it
won 1 of 8 against SilverGale24 himself. The player switched a third as
often as he did and Protected more. Since 13 Dec it also rotates as he did:
Gengar attacks while its own count runs if it has somewhere to go at 1, and
the singer that came in after the song Protects, then switches out to the
bench, so Gengar still has an escape. `claude/PERISH-TRAP-LESSONS.md` in the
project has the numbers.

**The bot back in step** (your yes, 13 Dec). In those 200 games the bot's
search ran past the 50-second hard limit on 50 turns. The stand-in choice was
drawn at random from Showdown's list, which still offers a switch while Mega
Gengar's Shadow Tag is unrevealed; in 10 games that switch was refused, and
the bot fell out of step (51 refused choices: a new full search for a turn
whose time had run out, answers landing on later requests, attacks into its
own partner). Now:
- the stand-in choice never switches a Pokemon Showdown says may be trapped,
  and never aims an attack at its own partner;
- a request asked again after a refused choice keeps the time it was first
  asked: it is answered within the turn's limit, at once if little is left,
  and at most 3 times;
- nothing is sent for a request that has passed, or when Showdown says it is
  waiting for no choice;
- once the time is up and the workers are told to stop, the search waits a
  moment (half a second) for the pairs still being worked out, then goes on
  without them. It used to wait for every one, and a step that does not look
  at the clock ran on for up to 6 seconds on a busy computer: that is what
  took it past the hard limit. Replayed in the cloud with the computer kept
  busy, three of those turns now stop at 45.6 seconds (they took up to 50),
  valuing as many plays as before.

The summary counts a refused switch as an illegal choice too, and shows
"Answered at once when asked again" when it happens.

**Measuring it:** 200 games against the scripted player with both changes,
`build\w20\w20_perish_scripted2.cmd` (about 7 hours):
```
python -m wpa.matches --format regmd --pool reports\bot\pool_regmd_perish.json --vs perish --team 1 --against 2 --games 200 --workers 2 --cores 3 --mega-four --lead-turns --out reports\perish_scripted2_w20 --logs battle_logs_bot\perish_scripted2_w20
```

## 45. Week 21: ladder sessions, and a dropped connection

The ladder sessions (four of 50 games, `build\w21\w21_ladder2.cmd`; run it
again for the next session, and the games carry on) play team 5 with every
Week 20 fix.

Twice the PC's connection to Showdown dropped while the bot waited for an
opponent (Windows' "The semaphore timeout period has expired"). The bot
stopped, and the first time it never ended: its window was closed, but two of
its worker processes ran on for hours with no window and kept
`build\w21\ladder.log` open, so the next session couldn't write to it
("The process cannot access the file because it is being used by another
process"). Since 14 Dec:

- a drop is seen at once (poke_env stops listening when the connection
  closes). Before a game begins, the bot waits 30 seconds, logs in again and
  searches for the same game, up to 3 times a run (`--reconnects`, on
  Showdown only). From 15 Dec a drop during a game is kept as a lost game
  (`won` false, with `crashed` saying the connection dropped), the bot logs in
  again the same way (the same limit of 3), looks for 20 seconds for the
  game's room and, if Showdown sent it again, waits for the game to end and
  keeps its result; the row's `rejoin` says whether the room came back. The
  summary counts such a game as lost, on its own line;
- a worker ends as soon as the bot that started it is gone;
- the session script first stops if a ladder bot is still running, ends any
  worker left behind by an earlier bot, and checks the log can be written.

If the drops keep happening, a network cable, or turning off the Wi-Fi
adapter's power saving, may help.

## 46. Week 21: an ability a Pokemon can't have

M-D's added statistics (Section 43, `wpa.gap_sets`) gave Regidrago the
ability Trace: a Mega Alakazam's Trace copying Regidrago's Dragon's Maw was
read the wrong way round. The engine believed Regidrago's Dragon moves 1.5
times weaker than they are. Heatran, Regieleki, Cobalion, Terrakion, Latias,
Dondozo and Grumpig had some of the same. Since 14 Dec:

- an unseen Pokemon is never believed to have an ability its species can't
  have: the likeliest one it can have, else its first (`hidden._ability`);
- `wpa.gap_sets` reads a Trace line the right way round: the tracer has
  Trace, and what it copied is the other Pokemon's.

The statistics file itself is unchanged; M-D's own statistics replace it in
January.

## 47. Week 21: opponents' items, and Fake Out and priority against threats

The PO, 14 Dec: "we also should track likely items (and confirmed items)
across opponents. There are ways to play around choice item Pokémon", and
"identify fake out & priority moves as good candidates to help with choiced
opponents. Even a resisted priority move can help with a hp-dependent move
like dragon energy".

**What the opponent book now reads about an item a player never showed**
(`wpa.book`):
- Struggle is not a move it chose. Struggle while it still had moves (a
  disabled move under a Choice item's lock) says a Choice item;
- moving before a faster Pokemon now counts its own partner too (their
  Regidrago moved before their Sneasler: a Choice Scarf);
- hitting and never taking Life Orb damage rules Life Orb out;
- each clean hit on one of ours (no critical hit, no Helping Hand, nothing
  the game so far decides) is checked with the damage calculator: the most
  it could do with no item, at 32 points and a raising nature, each ability
  its form can have, the field and both sides' stat stages as the log shows
  them, raised as far as each item can. An item that falls short of what it
  dealt is ruled out;
- a Choice item is read from these, and an item ruled out is never believed.

`python -m wpa.book show <player>` keeps the items a game showed ("item
shown") apart from the ones read ("item read"), with the evidence.
`python -m wpa.book items` counts, for each species across every player,
the items shown and read. Statistics thinner than 100 games for a species
take the items our games showed. Rebuild the book after a change like this
one, so that every game is read again:
```
python -m wpa.book build --fresh --format regmd --logs reports\pilot_regmd\logs
```
On the 194 ladder games, the items later shown were guessed right 223 times
of 244 with the book (222 before), 177 with the statistics alone.
SunRainCoach's Regidrago reads as a Choice Scarf: Struggle in game 168, it
moved before its own Sneasler in games 131 and 185, never Life Orb damage,
and its hits fit no item that raises damage.

**The search values early the plays that stop or cut a threat** (`wpa.advise.
disruptors_first`), after the knock-outs, up to 4: a threat is a foe whose
likely reply is an attack under a Choice item's lock, or Dragon Energy,
Eruption or Water Spout (power by its hit points). Our Fake Out on it stops
it (not a Ghost, an Inner Focus, a Covert Cloak); our hits that land before
it (a higher priority) cut such a move's power by the share of its hit
points they take. The resolver already plays both out (the hit points a
move is powered by are the ones when it moves). In game 131, turn 1, Fake
Out on Regidrago is now among the plays valued first. From 15 Dec neither a
Fake Out nor a priority hit counts where the field stops it: Psychic Terrain
(Indeedee-F's Psychic Surge) fails a priority move on a grounded foe, as the
resolver already plays it. It reads the terrain at the turn's start, so a
Rillaboom coming in to reset it is not credited.

## 48. Week 21: team preview keeps an answer to their threats

The PO, 14 Dec: "Are you bringing av rillaboom and fairy type primarina into
that matchup and preserving them in case the drago is in the back?" Against
SunRainCoach's Regidrago team the bot never brought both, led Salamence (weak
to Dragon) in all seven games, and twice led Primarina into their Mega
Gengar, whose Sludge Bomb knocked it out first.

`wpa.answers`, after the rule against leads that lost twice, against a player
the opponent book knows:
- their threats are the Pokemon in this preview they brought in at least
  half our games against them (two at least; three at most);
- an answer to a threat survives each of its likely attacks from full health
  (it at its strongest: 32 points and a raising nature in its attacking stat,
  its believed item and ability; ours as our sheet says, a Mega as the Mega)
  and hits it back for half its hit points, or has Fake Out or a priority
  move (Grassy Glide with our Grassy Surge);
- an answer is exposed when a Pokemon they lead with (two games and a third
  of ours at least) knocks it out from full health and is faster even at its
  slowest;
- the four keeps an answer to each threat that has one, and does not lead an
  exposed one when another pick avoids it; when no pick keeps them all, the
  best pick takes an answer in place of its second back one (never the last
  Mega Stone holder). The record's note names the answers.

Against SunRainCoach's Regidrago team (their book): answers to Regidrago are
Heatran, Rillaboom and Primarina; Rillaboom and Primarina are exposed (Mega
Charizard Y, Mega Gengar). Before: Primarina + Sneasler leading, Froslass +
Heatran behind; now Heatran + Sneasler leading, Froslass + Rillaboom behind.

`--no-answers` (ladder and local runs) switches it off. For a local test the
sparring account can be taken for a player of the book:
```
python -m wpa.matches --format regmd --pool reports\bot\pool_regmd_regidrago.json --vs engine --team 1 --against 2 --games 200 --workers 2 --cores 3 --mega-four --lead-turns --book reports\opponent_book_regmd.json --opponent-is SunRainCoach --no-answers --out reports\answers_w21 --logs battle_logs_bot\answers_w21
```
and the same without `--no-answers`. `pool_regmd_regidrago.json`: team 1 is
our team 5, team 2 SunRainCoach's Regidrago team as their games showed it
(Choice Scarf Regidrago, Mega Gengar, Charizard Y, Miracle Seed Rillaboom,
Life Orb Kingambit, White Herb Sneasler; usual spreads).

## 49. Issue 56: the Reg M-D games of 6 to 20 December

The models learnt M-D from 2 to 6 December (4,392 games). The replays since
then are added beside that corpus, in `data_md2`, so nothing the bot loads
changes. `build\w21\w21_tonight.cmd` runs these steps; by hand (about 45 minutes):
```
python -m wpa.new_games --corpus battle_logs_md --new reports\md_fresh --out data_md2 --hold-from 2026-12-18
python -m wpa.reparse --battle_logs_dir data_md2\battle_logs --out_dir data_md2\states --num_workers 6
python -m wpa.splits --add-format regmd --keep --dir data_md2\states --into splits.json --out data_md2\splits.json
python -m wpa.features --split-logs data_md2\logs --logs data_md2\battle_logs --splits data_md2\splits.json --shards 16
```
- The first step keeps each new game once, and holds back 18 to 20 December
  for comparing the current and the retrained models. The held-back games are
  in no split file: no model and no choice of settings may use them. It also
  lists the held-back games whose exact team pairing was not trained on
  (`data_md2\held_out\new_pairing.json`): by DEFINITIONS section 13 those are
  the ones the comparison counts.
- `--keep` is needed. The hash rule alone would have moved 8 games already
  split, 2 of them from test to train, because a new game with a smaller id
  renames its group. With it a new game follows its set or its pairing, and
  the step stops if any game already split would move or is missing. Its last
  line must read `moved: 0`.
- `splits.json` itself is only read.

## 50. Issue 56: the Reg M-D models trained again, and compared

**When:** after section 49 (`data_md2\done.txt` is there) and after issue 3's
corrected rules are on this computer, with no bot game running. **Double-click**
`training\retrain_regmd.cmd`. It can be stopped; clicked again, it carries on with the
step it was in. Finished steps are remembered in `reports\retrain_regmd\steps`; to do
one again, delete its file there.

| Part | What it does | Where it goes |
|---|---|---|
| 1 | tests; puts the games to compare on apart | `data_md2\compare` |
| 2 | bring, win, choice, lead and forced-switch models, and the win model with their sheet hidden | `models_md2` |
| 3 | the same games' features for the present models, then old against new | `reports\retrain_regmd\comparison.txt` |
| 4 | how strongly players pick their better choices, all and by rating | `models_md2\regmd` |

`models_v4`, `models_v4_avg` and `models_v4_preview` are only read. The bot goes on
playing with them until the product owner decides.

**The comparison** (`wpa.compare_models`) asks both sets of models about the same games:
- the validation games of the new split. The new win model stopped its training by
  them, which favours it a little;
- the days held back, 18 to 20 December, and of those only the games whose pair of
  teams nobody trained on. Nothing was chosen by them. The test split stays closed.

Every difference is paired and has a 95% interval that draws whole sets. The rule is
issue 56's: recommended when the win model's Brier score and log loss are both better on
both groups, with the whole interval on the good side, and no measure over all games is
worse with its whole interval on the bad side. Turns and ratings are printed beside it
and decide nothing.

## If something goes wrong

**`pip install -e ".[dev]"` fails because of `open-spiel`.**
This is a known, accepted issue - `open-spiel` is difficult to install on
some systems and is only needed for one specific module
(`vgc_bench/eval.py`, used for a kind of tournament analysis) that this
project isn't currently using. It's already been removed from the
dependency list for that reason. If `pip install -e ".[dev]"` still fails
mentioning `open-spiel`, check that `pyproject.toml`'s dependency list
doesn't have it listed - it shouldn't.

**Starting the server says the port is already in use.**
Something is already using port 8000 - most likely you (or someone else)
already has the server running in another terminal window. Look for an
existing terminal window running `node pokemon-showdown start` and use
that one instead of starting a second copy.

**The parser (Section 3) crashes or the computer becomes very slow.**
See the memory warning in Section 3 - this is almost always the very large
`logs_gen9championsvgc2026regmabo3.json` file combined with too many
`--num_workers`. Lower `--num_workers` and try again.

**Running a battle (Section 5) or the volume test (Section 6) says it
can't connect, or just sits there doing nothing.**
Almost always the local server (Section 2) isn't running - check that
terminal window first. If the server is running and it still hangs with no
error at all, this project has hit that exact symptom before from running
several live-battle commands back to back in the same long-running
process (a known issue, not something you did wrong) - closing the
terminal and starting a fresh one before trying again works around it.

**The volume test (Section 6) reports more than 2 failed battles out of
100.**
Stop and report it with the exact output rather than re-running it - see
the Week 2 dispatch's rules of engagement. This has not happened in
practice; if it does, something changed.

**`pytest` reports failures you don't understand, or CI shows a red X.**
Don't try to work around it by re-running or changing test files. Write
down the exact error message and stop - see
`docs/WEEK1-DISPATCH.md`'s rules of engagement for what to do next.

**The splitter or the report (Sections 10-11) stops with `not a state file:`
and a file name.**
Something that is not a battle record is sitting inside `wpa_states/` - most
often `splits.json` saved there by mistake. Both tools refuse to guess, and
stop. Move the file out (`splits.json` belongs in the repo's top-level
folder) and run the command again. Do not delete anything else in
`wpa_states/`.

**The splitter stops with `UnknownFormatError: unrecognised battle tag`.**
A file in `wpa_states/` belongs to a battle format the project has not been
told about, and it will not guess which one. Stop and report the exact tag
in the message; adding a format is a small code change, not something to
work around.

**The splitter stops with `CannotSplitError: cannot give every format its
own train, validation and test sets`.**
One format has too few independent games to fill all three splits. This is
the splitter refusing to produce a split that would be unreliable. Stop and
report the whole message.

**The report (Section 11) prints different numbers from the ones listed
there.**
With the same data and the same `splits.json` the numbers should match
exactly. Check that `wpa_states/` is the full re-parse (Section 9) and that
`splits.json` was made from it, then stop and report both sets of numbers
rather than re-running.

**`ruff` or `pyright` "is not recognized" (Section 12).**
Use `python -m ruff ...` and `python -m pyright` instead. If that says "No
module named ruff", the dev install has not been done on this computer: run
`pip install -e ".[dev]"` from the repo root (Section 1, step 5) and try
again.

**Nothing here covers the problem.**
Same answer: stop and ask rather than guessing, especially for anything
touching licensing, payment, credentials, or a parse failure rate above 5%.
