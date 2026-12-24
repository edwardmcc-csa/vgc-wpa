# Your mistakes and your progress (#15)

Which mistakes you make, in which situations, and whether they cost you less than they used to. Luck is kept apart.

## Use it

| To | Do |
|---|---|
| File a game | Drag a saved replay onto `review\add_to_my_mistakes.cmd` and type your Showdown name. About 10 minutes |
| See them all together | Double-click `review\my_mistakes.cmd` |

Don't file a game while the bot is playing: both want the whole processor.

Each game becomes one small file in `reports\mistakes`, without any player's name.

## What counts

| | |
|---|---|
| Mistake | the best of your likely choices was worth 3 points or more above yours (DEFINITIONS 10.2) |
| Unsure | the better choice is one that players rarely make, or the turn has a rule the engine doesn't fully know. Shown, never counted |
| Not judged | the engine couldn't compare |
| Luck | what the dice did. Added up by itself, in no other figure |

A mistake can be of two kinds, one for each Pokemon. If the log doesn't show what a Pokemon would have done, because it fainted or flinched first, nothing is said about it.

| Kind | You |
|---|---|
| switching | stayed in, switched out, or brought in the wrong one |
| protecting | protected or didn't |
| speed control | used it or left it out |
| attack or support | attacked where support was better, or the other way round |
| which attack, which support move, targeting, Mega Evolution | what the name says |
| team preview, who to send in | led with others, or sent in another |

| Phase | |
|---|---|
| opening | turns 1 and 2 with nobody down |
| endgame | a side has lost two of its four |
| middle | the rest |

The other team's type comes from `docs/PLAYSTYLES.md`.

A habit is a kind of mistake in at least three games. Progress compares the first half of your games with the second and needs ten games. It says "better" or "worse" only when a 95% interval that draws whole games is on one side of zero. Games that another version of the models judged are left out until you file them again, because the costs aren't on one scale.

## Is the engine right about your mistakes?

Nobody knows yet. To find out, a strong player labels decisions without seeing what the engine thinks:

    .venv\Scripts\python -m wpa.mistakes sheet reports\label.csv --n 60

Open `reports\label.csv` in Excel. For each row, look at the position before that turn in the replay and write `mistake`, `fine` or `unsure` under "verdict". Under "what kind" you can write a kind from the table above. Then:

    .venv\Scripts\python -m wpa.mistakes check reports\label.csv

It gives how often the two agree with an interval, how many of each one's mistakes the other also sees, and the agreement beyond chance. Under 50 labels it says that this is too few.
