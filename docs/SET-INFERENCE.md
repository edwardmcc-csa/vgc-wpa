# What their Pokemon probably carries (#10)

In a game without team sheets the engine guesses each hidden set: the likeliest moves, item and ability, one by one, as one guess with no doubt in it. This keeps every complete set that people really bring, each with its chance, and moves whole sets as the game shows things.

## Use it

**Once,** to collect the sets (about a minute, from training games only; no player's name is kept):

    python -m wpa.set_inference build --logs data_md2\battle_logs --splits data_md2\splits.json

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

- **Whether the bot wins more with it.** The engine can use these sets since #81 (below), as a switch that is off. Only games on the PC can show whether its choices get better.
- The test games are best-of-three games with open sheets. People on the closed-sheet ladder may bring other sets.
- Which four they brought is not part of a set here. `wpa.bring` does that, and #14 improves it.
- Stat points are averaged over the ones people most often run.

# What they can do, counted from whole sets (#81, a switch, off)

The engine's one guess has four moves and one item for each hidden Pokemon. A play outside that guess is impossible to it, and a Choice item it only guessed locks the Pokemon to its last move. In an expert's 12 ladder games it had ruled out the opponent's real play on 15 of 64 turns, among them the surprise Trick Room in his only loss.

With `--whole-sets`, every play counts by the chance that the Pokemon can make it. The opponent model says how a player with a given set chooses; that is averaged over the sets the game still allows. In a set with a Choice item only the last move is left, an Assault Vest means no status moves, and a Mega Evolution needs its stone. Damage, Speed and items use the likeliest whole set. A Pokemon that the opponent book has seen this very player bring keeps the book's guess.

    python -m wpa.set_inference build --logs data_md2\battle_logs --splits data_md2\splits.json
    python -m wpa.matches --vs engine --whole-sets

(and `--whole-sets` for `python -m wpa.ladder`).

## Does the engine foresee their play better?

All 377 validation games of Reg M-D with open sheets, both sides, every turn: 4,720 turns. Their sheet was hidden from the engine; the sets come from 3,446 training games.

| | One guess (today) | Whole sets | Their sheet known |
|---|---|---|---|
| ruled out what they really did | 16.2% | **3.3%** | 0.7% |
| called it at least 5% likely | 38.8% | 39.3% | 45.0% |
| had it on the search's list of 12 | 48.9% | **52.0%** | 58.7% |
| log chance given to it (higher is better) | -3.817 | **-3.622** | -3.232 |

The gain in log chance is +0.195 a turn (95% interval +0.164 to +0.228, whole games drawn), a third of what knowing their sheet would give. It adds about a twentieth of a second a turn.

To measure again:

    python -m wpa.reply_check --logs data_md2\battle_logs --splits data_md2\splits.json --games 400 --out reports\replies_today.jsonl
    python -m wpa.reply_check --logs data_md2\battle_logs --splits data_md2\splits.json --games 400 --against reports\replies_today.jsonl --whole-sets

**What it doesn't fix.** The real play is still off the list on nearly half of the turns, and mostly not for want of the right set: with the sheet known it is off on 41%. That is #84. On turns where one guess already allowed the real play, spreading the chance costs a little (-0.077 a turn); 611 of the 766 turns it had ruled out are now allowed for.
