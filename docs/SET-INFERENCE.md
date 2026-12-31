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

(That last sentence was measured with two faults, corrected in #131 below: items that the calculator doesn't know counted as a perfect fit, and a few lines of the turn itself were read.)

To measure again: `python -m wpa.set_inference check --logs FOLDER`, with games that weren't learned from.

## What it doesn't show

- **Whether the bot wins more with it.** The engine can use these sets since #81 (below), as a switch that is off. Only games on the PC can show whether its choices get better.
- The test games are best-of-three games with open sheets. People on the closed-sheet ladder may bring other sets.
- Which four they brought is not part of a set here. `wpa.bring` does that, and #14 improves it.
- Stat points are averaged over the ones people most often run.

# What they can do, counted from whole sets (#81, on for the ladder bot)

The engine's one guess has four moves and one item for each hidden Pokemon. A play outside that guess is impossible to it, and a Choice item it only guessed locks the Pokemon to its last move. In an expert's 12 ladder games it had ruled out the opponent's real play on 15 of 64 turns, among them the surprise Trick Room in his only loss.

With `--whole-sets`, every play counts by the chance that the Pokemon can make it. The opponent model says how a player with a given set chooses; that is averaged over the sets the game still allows. In a set with a Choice item only the last move is left, an Assault Vest means no status moves, and a Mega Evolution needs its stone. Damage, Speed and items use the likeliest whole set. A Pokemon that the opponent book has seen this very player bring keeps the book's guess.

    python -m wpa.set_inference build --logs data_md2\battle_logs --splits data_md2\splits.json
    python -m wpa.matches --vs engine --whole-sets

`python -m wpa.ladder` does it by itself for Reg M-D since 31 December 2026 (the PO's decision); `--no-whole-sets` turns it off, and the damage clues with it. Everywhere else it is off unless asked. If the book is missing, the ladder run stops before the login and says how to make it.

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

# The item, read from the damage (#131, on for the ladder bot)

An Assault Vest takes a third off every special hit, and a Choice Band or Specs adds half. That stands out from what is unknown. On 10,000 hits of real games, against what the calculator expects without a vest:

| Special hits on a Pokemon | Middle | 9 of 10 between |
|---|---|---|
| without Assault Vest | 100% | 78% and 132% |
| with Assault Vest | 65% | 49% and 86% |

With `--damage-clues` (it needs `--whole-sets`) the bot's guess at a hidden set counts every hit and turn order before the turn.

    python -m wpa.matches --vs engine --whole-sets --damage-clues

`python -m wpa.ladder` does this by itself for Reg M-D too; `--no-damage-clues` turns it off.

## What had to be corrected first

- **An item that the calculator doesn't know counted as a perfect fit.** Its chance was 1.0 next to real chances of a few percent, so after one hit a Berserk Gene or an Incinium Z beat the Assault Vest. Now nobody can say anything about such a set, and it stays as likely as it was.
- **With a hidden sheet no guessed item was ever held.** The board has no item for a hidden sheet, and that was read as "its item is gone". Now an item is gone only when the game showed it go.
- **Mega Evolution forgot its stone** when the sheet was hidden.
- **A few lines of the turn itself were read** when a whole game was given.

## How doubt about stat points is counted

Nobody sees the other side's stat points. All hits that the same stats decide may therefore be stronger or weaker than the calculator's by one same factor, 15% as one standard deviation. A bulky Pokemon takes less from every hit, and three such hits are hardly more of a sign than one. Where the bot's own stat points are known it is 10.6%, because half of the doubt is gone. Read as if the points were known exactly, the guess gets worse than without any damage (67.8% against 68.9%).

The 15% was chosen on the same validation games as the results below, out of 3, 7, 10, 13, 15 and 20%. From 10 to 20% the results hardly differ.

## How good it is

6,993 guesses at an item that the game hadn't shown, on Reg M-D validation games that nothing learned from (at most six games of any player), the sheet hidden, two turns of each side:

| Right first guess | Whole sets | With damage | Difference (95% interval) |
|---|---|---|---|
| all | 68.8% | 70.2% | +1.4 (+0.7 to +2.1) |
| Assault Vest | 83.3% | 85.0% | +1.7 (+0.3 to +3.2) |
| Choice items | 55.4% | 62.2% | +6.8 (+3.2 to +10.4) |
| other items | 67.2% | 67.8% | +0.6 (-0.1 to +1.2) |
| all, after three hits or more | 71.0% | 74.4% | +3.4 (+1.3 to +5.7) |

The chance given to the real item rises by 2.3 points (2.0 to 2.7). After one special hit on it, 89% of the Assault Vests are found instead of 83%, and 1.2% of the others are taken for one instead of 4.4%.

In these games neither side's stat points are known. The bot knows its own, so it should do somewhat better. It takes 0.15 seconds a turn, 2 at most.

## What it doesn't show

- **Whether the bot wins more with it.** Told every real item, it chose better by 0.38 points of win chance a turn (#10). That is the most that a better first guess at the item can bring.
- **What to do when it stays unclear.** In 4 of 10 cases no item reaches 60%. Weighing several items is the second half of #131.
