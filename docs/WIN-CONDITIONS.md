# Who wins from here (#11)

At a turn's start: which of your Pokemon beats each of theirs one on one, which one you can't lose, which can go first, each side's way to win, and whether a Perish Trap can still be escaped.

## Use it

Drag a saved replay that shows both team sheets onto `review\who_wins.cmd`. It asks for your Showdown name and a turn.

## What it says

| Line | Means |
|---|---|
| Who beats what they have left | one on one, from the hit points, stages, status, items, weather, terrain and screens on the board |
| Keep | the only one of yours that beats something they have left |
| Can go first | it beats nothing they have left |
| Your way to win, their way to win | the one that beats most of what is left, and what still stops it |
| When their Tailwind or Trick Room ends | the matchups that turn in your favor then, so stalling helps |
| Perish Trap | Perish Song with Shadow Tag, and who gets out (a Ghost, a Shed Shell, a switching move) or knocks the trapper out in time |

A Pokemon behind loses a turn coming in. One that hasn't been seen counts by the chance that it was brought. No Pokemon is named in the rules.

## Does it say anything about who wins?

Yes, a little more than counting does. Measured on public Reg M-D best-of-three games:

- **learned from** 3,600 games of 16 and 17 December: how much Pokemon left, hit points left and the matchup edge weigh;
- **tested on** 12,913 turns of 779 later sets (23 and 24 December). None of these games is in the project's splits or in the frozen benchmark.

| Turns | Gain in log loss from the matchup edge (95% interval, whole sets drawn) |
|---|---|
| all | 0.0175 (0.0105 to 0.0246), from 0.5388 to 0.5213 |
| turn 1 | 0.0021 (-0.0044 to 0.0093): nothing proven |
| turns 2 to 4 | 0.0145 (0.0077 to 0.0215) |
| turn 5 and later | 0.0248 (0.0115 to 0.0382) |
| both teams' pairing never met before | 0.0172 (0.0093 to 0.0246) |
| a Regidrago on either side | 0.0200 (0.0053 to 0.0357) |

When one Pokemon falls, the player goes on to win 2.6 points less often than Pokemon and hit points alone say if it was one to keep (interval 0.7 to 4.6 less, 1,250 times), and 2.1 points more often if it was another one (0.9 to 3.1 more, 3,116 times).

To measure again: `python -m wpa.win_conditions_check --train FOLDER --test OTHER_FOLDER`.

## What it doesn't do

- **Not compared with the engine's own win model,** which already sees damage. This may tell it nothing new. That comparison needs the trained models.
- **Perish Trap wasn't measured.** The test games had too few Politoed and Mega Gengar teams. Its rules are only tested on made-up boards.
- **A duel is rough:** average rolls, no partner, Protect, switching, misses or critical hits, and the stat points most people run.
- It says which matchups are good, not what to do this turn.
- Ability tricks that change a duel, such as Unburden, Disguise or Commander, aren't played out.
