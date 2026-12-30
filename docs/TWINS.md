# The bot against its twin (#56, criterion 6)

Does a change make the bot win more? Seven of the eight sparring partners lose 90% of their games or more, so they can't show it (#96). Here the bot plays itself.

Four things are under test:

| Thing | Switch | Ticket |
|---|---|---|
| The new models | `--models models_md2` | #56 |
| Whole hidden sets | `--whole-sets` | #81 |
| The last two counted to the end | `--duels` | #82 |
| Rare boards left out | `--skip-rare` | #90 |

In every game both sides are the same bot, and each of the four is on for exactly one side. So every game counts for all four questions, and 50% means that a thing makes no difference. The teams are the 40 popular ones. Each pair of teams plays two games, with the sides swapped.

## Play and read

    python -m wpa.twins play --hours 10
    python -m wpa.twins report

It needs the local Reg M-D server (runbook, section 29) and the book `reports\sets_regmd.json` (docs/SET-INFERENCE.md). It can be stopped at any time. Started again, it goes on where it was. The table is in `reports\twins\summary.txt`.

Two games run at the same time, with two processor cores and about 2.5 GB of memory for each side. With less than 10 GB free, use `--workers 1`.

The report also shows:

- **only the games in which a switch could act**, when that isn't all of them. Counting to the end needs one Pokemon left on each side. Leaving out rare boards matters on turns with two or more moves that hit both foes;
- **how often the side that sends the challenge won.** 50% is expected. If it is clearly uneven after 600 games, the report asks for the reason (#107).

## One thing at a time, and unusual teams (#107)

A thing that is settled can be left out, so that the others get the games. The new models are left out once the bot uses them (`training\promote_regmd.cmd`):

    python -m wpa.twins play --switches whole-sets duels skip-rare --out reports\twins2 --hours 10

Whole hidden sets help when a set is unusual, and the 40 popular teams hardly have any. This makes a pool of 200 teams drawn from the ladder as they come up there, only from games that no model and no book of sets learned from, and plays with them:

    python -m wpa.twins ladder-pool --pool reports\bot\twins_ladder.json
    python -m wpa.twins play --switches whole-sets duels skip-rare --pool reports\bot\twins_ladder.json --out reports\twins_ladder --hours 10

Each kind of run has its own folder. It refuses to go on in a folder with other settings.

## The new search (#123)

`--adaptive` can be tested the same way, when it is named. `--both` is for what both sides have on, as the ladder bot does with rare boards left out:

    python -m wpa.twins play --switches adaptive --both skip-rare --pool reports\bot\twins_ladder.json --out reports\twins_adaptive --hours 10

`--damage-clues` (#131) reads more into the whole hidden sets, so both sides need those:

    python -m wpa.twins play --switches damage-clues --both whole-sets skip-rare --pool reports\bot\twins_ladder.json --out reports\twins_clues --hours 10

`--guards` (#94) foresees when a foe uses Protect. Learn it first with `scripts\learn_guards.cmd` (docs/GUARDS.md). It is learned from people, and the twin guards as the engine does, so this can understate it:

    python -m wpa.twins play --switches guards --both skip-rare --pool reports\bot\twins_ladder.json --out reports\twins_guards --hours 10

What the search does is in `docs/ADAPTIVE-SEARCH.md`.

## Only the endings (#107)

Only one whole game in eight gets to one against one. This starts there, from real ladder games that no model learned from:

    python -m wpa.twin_endgames play --positions 300
    python -m wpa.twin_endgames report

Each ending is played with the count on for either side and the same dice. It needs no server. Several can run side by side with `--part 0 4`, `--part 1 4` and so on. The engine's own turn rules play the turns, both sheets are open, and after the first turn the plays are weighed by their worth alone.

## How sure the answer is

| Games | Share of wins that counts as "wins more" |
|---|---|
| 160 | 58% |
| 320 | 56% |
| 640 | 54% |
| 1,280 | 53% |

A night is about 300 games. A smaller gain than the one in the table stays "not told apart".

One of these four can look better or worse by chance in one of five cases, because each has its own 5% limit. A result close to the limit needs another night.

## What it can't show

- **It is the bot against itself**, not against people. A thing that helps only against human habits stays hidden.
- **Each side has 2 cores.** The ladder bot has 6, so it looks at more plays there.
- **A side that runs out of time has lost.** The report says how often that happened.

## One bot against its twin by hand

    python -m wpa.matches --vs twin --format regmd --pool reports\bot\pool_regmd.json --games 20 --workers 2 --cores 2 --mega-four --lead-turns --duels --theirs="--whole-sets"
