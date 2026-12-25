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
