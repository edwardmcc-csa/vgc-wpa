# When a foe will guard (issue 94, opt-in)

The choice model gives Protect nearly the same chance on every turn. On games it hadn't
seen it expected a guard 21% of the time when one came, and 19% when none did.
`wpa/guards.py` asks that one question by itself, from signs on the board that a player
reads too, and puts the answer in the choice model's place for the guard alone. The other
plays keep their proportions among themselves.

**It is off by default.** `--guards` turns it on in `wpa.matches`, `wpa.ladder` and
`wpa.twins`. It works with hidden sheets, with `--whole-sets`, and with `--cores`.

## On the PO's PC (no games played)

Double-click `scripts\learn_guards.cmd`, or run:

```cmd
python -m wpa.guards build-check
```

It reads up to 6,000 training games (at most six of any player), learns the weights, and
then asks 1,540 validation games. That takes about ten minutes. The weights go to
`reports/guards_regmd.json` and the check to `reports/guards_check.txt`, both only on this
computer. The test split is never read.

## What it learned

What each sign does to the odds of a guard (5,759 training games, 104,737 chances):

| Sign | Odds |
|---|---|
| A Perish count runs on a foe | x 4.6 |
| How hard it can be hit: a knockout instead of nothing | x 4.3 |
| A foe can use Fake Out | x 2.8 |
| Trick Room is up and it moves last | x 2.1, and x 2.6 more on its last turn |
| Its attack is raised | x 1.7 |
| The foes have Tailwind | x 1.5, and x 1.8 more on its last turn |
| It has guarded earlier in the game | x 1.3 |
| Its partner guarded last turn | x 0.6 |
| Its partner can use Fake Out | x 0.5 |
| Trick Room is up and it moves first | x 0.5 |
| It guarded last turn | x 0.35 |

All 28 signs are in `SIGNS` in `wpa/guards.py`.

Choices that the log doesn't show count too, where they are known not to be a guard: a
guard comes before nearly every move, so a Pokemon that fell or flinched before it could
act had chosen something else. Learning from the shown choices alone made guards look more
common than they are.

## Result on the validation games (30 December 2026)

1,540 games in 879 sets, 27,848 chances to guard; a guard came on 16.6%.

| | Today | With the signs |
|---|---|---|
| Expected on average | 19.2% | 16.9% |
| Expected when a guard came | 20.6% | **25.7%** |
| Expected when none came | 19.0% | **15.2%** |
| Told apart (0.5 is a coin toss, 1 is perfect) | 0.55 | **0.73** |
| Squared error (lower is better) | 0.145 | **0.125** |

The gap between a guard and none grows by 8.8 points (95% range 8.2 to 9.4, whole
best-of-three sets drawn again). When it says 30 to 40%, a guard comes 34% of the time.
Above 50% it is a little too sure: it says about 60% and a guard comes 49%.

### With the engine's own weighing of replies

The engine also makes the better replies for the foe more likely (the strength in
`models_v4\regmd\strength.json`), and that already tells it something about guards. So
the same question again, after that step: 222 validation games, one turn of each, 500
chances to guard, 354 choices that the log shows in full.

| | Today | With the signs |
|---|---|---|
| Told apart | 0.67 | **0.78** (0.11 more, 0.06 to 0.15) |
| Squared error | 0.147 | **0.121** (0.026 less, 0.016 to 0.037) |
| Mean log chance of the choice made | -2.04 | **-1.91** (0.13 more, 0.07 to 0.19) |

The strength fits as before (best at 9.1 with the signs, 9.8 without; it is 10.5), so it
isn't learned again.

## Limits

- It is learned from Reg M-D games with both team sheets known. With a hidden sheet, some
  signs rest on the guess at the foe's set.
- Two Pokemon of a side still choose independently of each other.
- It is learned from people. The bot's twin guards when the engine says so, not when a
  person would, so games against the twin (`docs/TWINS.md`) can understate it. Real turns,
  with the reply that really came, are the better test.
- Nobody has shown yet that the bot picks better plays or wins more games with it.
