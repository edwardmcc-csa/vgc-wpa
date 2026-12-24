# What a change to your team gains and gives up (#17)

Change a move, an item, a nature, stat points or a whole Pokemon, and see what it does against 300 teams that people really bring.

## Use it

**Once,** to collect the opposing teams (a few seconds, from training games only; no player's name is kept):

    .venv\Scripts\python -m wpa.team_change build --logs data_md2\battle_logs --splits data_md2\splits.json

**Compare two versions:** save both as text files, as Showdown exports them, and drag both onto `review\compare_teams.cmd`. It shows which is the old and which the new one.

**Look for better stat points** for one Pokemon:

    .venv\Scripts\python -m wpa.team_change points my_team.txt --mon Kingambit

A team that Showdown's own team check refuses isn't compared; it says why.

## What it shows

| | |
|---|---|
| beats ... of their Pokemon one on one | each changed Pokemon against every Pokemon of the 300 teams, before and after |
| moves first against | Speed by itself, because a duel undervalues it |
| now beats, no longer beats | which sets, and on how many of the teams |
| the whole team | the share of an opposing six that somebody of yours beats, with a 95% interval that draws whole opposing teams, and the same by play style |
| a trade | duels went one way and Speed the other |
| Not counted | support moves and healing items that you gave up or gained |

The search for stat points leaves Speed alone (add `--speed` to change that). It searches on half of the teams and is judged on the other half, so points that only fit the teams they were tuned on don't pass.

## Your versions are safe

Your files are only read. Each version you compare is also kept in `reports\team_versions` under its date and content. A kept file is never written over.

## What it can't tell you

- **It doesn't say how many more games you'd win.** A duel has no partner, no Protect, no switching, no misses and no healing. Only games can say it (`wpa.matches` on the PC).
- Bulk looks better in a duel than in doubles, where two Pokemon can attack one. Read a find that gives up attack with that in mind.
- The opposing stat points are the ones people most often run. Nobody's are shown.
- Every opposing team counts the same, however strong its player.
