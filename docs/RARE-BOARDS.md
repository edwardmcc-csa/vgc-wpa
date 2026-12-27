# Boards that almost never happen (#90)

Two Blizzards into a Heat Wave: every mix of freezes, burns, misses and critical hits is a board of its own, and the engine followed each to the end. With `--skip-rare` (on `python -m wpa.matches` and `python -m wpa.ladder`) boards less likely than 1 in 100,000 are left out while a turn is worked out. What is left is scaled back to 100%. On by default for `python -m wpa.ladder` on both servers; use `--no-skip-rare` to keep all boards. `--skip-rare` remains accepted. Off unless asked for `python -m wpa.matches`. Only live advice uses it, not the report after a finished game.

## Where the time goes

1,518 pairs of plays from 253 real Reg M-D turns, drawn as the players choose them:

| Spread moves in the pair | Pairs | Seconds on average | Slowest |
|---|---|---|---|
| none | 753 | 0.03 | 0.8 |
| 1 | 583 | 0.2 | 7 |
| 2 | 149 | 1.0 | 35 |
| 3 | 31 | 2.3 | 21 |

Pairs with two or more are 12% of all and take 62% of the time.

## What leaving them out does

| Pairs | Limit | Time | Win chance moves by, on average | At most |
|---|---|---|---|---|
| 14 slowest and 10 others | none | 91 s | | |
| | 1 in 1,000,000 | 41 s | 0.1 points | 1.2 |
| | **1 in 100,000** | **24 s** | **0.15 points** | **1.3** |
| | 1 in 10,000 | 13 s | 0.4 points | 3.8 |
| 56 others with two or more spread moves | none | 31 s | | |
| | **1 in 100,000** | **14 s** | **0.1 points** | **1.6** |

So it is two to four times faster, not the ten times that the ticket asks for.

## On the bot's clock

The 30 slowest turns of the sample, 40 seconds each, one processor core:

- Plays looked at: 5 before, 8.5 now (middle values).
- The same play was picked on 29 of 30 turns. On the other one the new pick was 3.3 points better.

The gain is small because even the slow turns usually look at the best play first. More would come from making the resolver itself faster: most of the time goes into comparing boards (`_World.key`) and into the chances of side effects (`_secondaries`).

## With several cores

Until 25 December the switch did nothing in games with `--cores`, and the ladder bot plays with 6. The pairs are worked out by worker processes there, and they were not told. Now they are.
