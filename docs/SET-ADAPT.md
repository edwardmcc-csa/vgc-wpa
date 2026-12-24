# Team preview inside a best of three (#14)

After a game both players know who led, who came and who won. This says what the other player will probably lead and bring next, and which of your ninety ways to bring four and lead two has the best matchups against that.

## Use it

**Once,** to learn how people change (a few minutes, from training games only; no player's name is kept):

    .venv\Scripts\python -m wpa.set_adapt build --logs data_md2\battle_logs --splits data_md2\splits.json

**Then** drag the set's finished games onto `review\next_game.cmd` and type your Showdown name. Both team sheets must be shown. Official events allow no such help during a match: use it to practise and to look back.

## What people do

From 2,984 previews of 23 December that nothing here had learned from or been chosen on:

| | After a win | After a loss |
|---|---|---|
| they lead the same two again | 56% (95% interval 52% to 59%) | 32% (29% to 35%) |

So a winner is readable and a loser much less so. That is why the last game's result is in the model.

## How good the guess is

The chance that each way of guessing gave to what the player really chose (geometric mean; blind guessing gives 6.7%):

| | Previews | Leads: this | Leads: the engine's model today | Four: this | Four: the engine's model today |
|---|---|---|---|---|---|
| game 1 | 1,266 | **7.6%** | 7.5% | 7.6% | 7.6% |
| after a win | 833 | **16.9%** | 14.0% | **19.2%** | 18.8% |
| after a loss | 833 | **9.2%** | 8.8% | 10.9% | 10.9% |
| later games, player never met | 650 | **10.6%** | 9.6% | **12.7%** | 12.0% |

Bold: the 95% interval of the difference (whole sets drawn) is above zero. Both ways learned from the same 2,000 games of 22 December. The likeliest lead was right 55% of the time after a win and 32% after a loss.

In game 1 there's nearly nothing to know, and neither way finds much: the gain there is real but tiny.

## How good the picks are

Your plans are ranked by one-on-one matchups (`wpa.duels`) against everything they may bring, weighed by how likely it is. For the same 2,984 previews, the plan each player really chose was given its place in that ranking:

| The plan they chose was, by this ranking | They won |
|---|---|
| in the worst third | 47.2% (44.4% to 49.7%) |
| in the middle | 50.0% |
| in the best third | 52.8% (50.1% to 55.4%) |

So the ranking says something real, but little: about 5 points from one end to the other. It isn't proof that following it wins games. Strong players may simply choose better and also play better.

"Edge +4" means that the matchups are worth about 4 points above even. "In the worse cases" is what one in ten of their likely plans leaves you with.

## What it doesn't do

- **The bot doesn't use it yet.** Team preview in the bot also plays turn 1 out. Whether this helps it needs games on the PC.
- It doesn't know weather and Tailwind plans, Fake Out, redirection or who works well together.
- It counts only what came out. A Pokemon that was brought and never shown isn't guessed.
- It learns how the average player changes, not how this one does.
- All the test games are newer than the project's splits and the frozen benchmark, so nothing closed was opened.
