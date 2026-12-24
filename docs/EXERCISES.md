# Practice from your own games (#16)

A turn from one of your games, as you saw it then. You choose, and then you see what the engine thinks of it and what you did at the time.

## Use it

| To | Do |
|---|---|
| Try it with an example | Double-click `practice\index.html` |
| Make exercises | Drag a saved replay onto `practice\make_exercises.cmd` and type your Showdown name. About 12 minutes for three |
| Practise | The page opens by itself. Later, open `reports\exercises\practice.html` |

Don't make exercises while the bot is playing: both want the whole processor.

## How it works

- **Which turns:** two that cost you most, and one where you chose well. With only mistakes, "not what I did" would always be right. Turns with a rule that the engine doesn't fully know are left out.
- **No hindsight:** the position is read from the log cut off at the start of that turn. The exercise doesn't say which game it is or how it went until you have answered. Pokemon of theirs that hadn't come in are shown as "not seen yet".
- **More than one right answer:** every choice within 3 points of the best counts as right (DEFINITIONS 10.2). A turn where all likely choices are about as good makes no exercise.
- **The choices you get:** the best, another right one where there is one, what you did, and the ones players make most. Six at most, in an order that says nothing.
- **When it comes back:** right in a row, after 2, 4, 8, 16 and then 30 days. Wrong, tomorrow.

Your answers are remembered in that browser on that computer. The page fetches nothing from the internet. The answers are inside the file, so somebody who opens its source can read them.

## Limits

The win chances are the engine's. A strong player may disagree, and nobody has compared the two yet (#15 has the tool for that). It needs a game that shows both team sheets, as tournament-format games do.
