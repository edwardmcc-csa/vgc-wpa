# What their Pokemon probably carries (#10)

In a game without team sheets the engine guesses each hidden set: the likeliest moves, item and ability, one by one, as one guess with no doubt in it. This keeps every complete set that people really bring, each with its chance, and moves whole sets as the game shows things.

## Use it

**Once,** to collect the sets (about a minute, from training games only; no player's name is kept):

    .venv\Scripts\python -m wpa.set_inference build --logs data_md2\battle_logs --splits data_md2\splits.json

**Then** drag a saved replay onto `review\their_sets.cmd` and type your Showdown name and a turn. A game without team sheets needs your team in `my_team.txt`.

## What moves the belief

| Sign | What it does |
|---|---|
| a move, item or ability is shown | only sets that have it stay, so the rest of the set follows |
| the moves it chose | a move that people nearly always use at once, and that hasn't come, becomes less likely; a second move without leaving the field speaks against a Choice item |
| a teammate's item | the same item isn't held twice |
| damage and who moved first | sets that explain them better gain |

A share always stays for a set nobody was seen with. Each sign is allowed to be wrong some of the time, so nothing is ruled out by one odd hit.

## How good it is

Learned from 2,000 public Reg M-D games of 22 December (1,815 different sets). Tested on 1,642 games of 716 later sets (23 and 24 December), at every turn's start, on everything still hidden about the Pokemon that had been on the field. These games are newer than the project's splits and the frozen benchmark, so nothing closed was opened. Those games show the sheets, which is how the truth is known; the belief never reads them.

| | Hidden moves right | Hidden item right | Error, moves | Error, item |
|---|---|---|---|---|
| **whole sets (this)** | 82.6% | 59.3% | 0.730 | 0.541 |
| each part by its own usage | 80.0% | 52.3% | 0.846 | 0.612 |
| the engine's one guess today, from the same games | 80.0% | 52.7% | 1.102 | 0.946 |

Error is the summed squared error for one Pokemon at one turn; lower is better. Against the engine's guess the difference is -0.373 for moves (95% interval -0.394 to -0.350) and -0.405 for items (-0.427 to -0.382), whole best-of-three sets drawn. When neither player had a game in the book it holds too: 80.5% and 59.2%, against 78.3% and 55.4%.

**When it says 70%, is it so?** For moves, nearly always. For items it is too sure in the middle:

| It said, on average | 2% | 15% | 24% | 35% | 45% | 55% | 65% | 74% | 86% | 98% |
|---|---|---|---|---|---|---|---|---|---|---|
| the move was there | 1% | 12% | 20% | 30% | 46% | 64% | 70% | 78% | 82% | 97% |
| the item was there | 3% | 19% | 22% | 25% | 28% | 51% | 64% | 73% | 76% | 91% |

**The question that decides turns:** can this Pokemon knock mine out now? Asked 15,932 times in 300 games, the squared error against the open sheet is 0.025 with this and 0.033 with the engine's guess (difference -0.008, interval -0.011 to -0.005).

**What each sign adds.** Nearly all of it comes from keeping sets whole. The moves chosen add a little (item error -0.006). Damage and turn order, on 500 games, add a little for items (-0.012, interval -0.023 to -0.001) and nothing for moves.

To measure again: `python -m wpa.set_inference check --logs FOLDER`, with games that weren't learned from.

## What it doesn't show

- **The engine doesn't use this yet,** and nobody knows whether its choices get better with it. `sheet_guess` gives the likeliest whole sets in the shape the engine reads, but the comparison needs the trained models and games on the PC.
- The test games are best-of-three games with open sheets. People on the closed-sheet ladder may bring other sets.
- Which four they brought is not part of a set here. `wpa.bring` does that, and #14 improves it.
- Stat points are averaged over the ones people most often run.
