# What a rating stands for (#45)

A ladder is a platform, season, regulation and match format together. Champions and Showdown ratings are different numbers on different ladders, and so are the best-of-three and single-game ladders of one platform. `wpa.rating_standing` never converts or mixes them.

## A percentile needs a documented population

    {"platform": "showdown", "season": "2026-12", "format": "regmd", "match_format": "bo3",
     "taken": "2026-12-20T00:00:00Z", "source": "where it comes from, in words",
     "covers": "everybody", "ratings": [1012, 1034, ...]}

- `covers` is `everybody`, `a sample`, or words for a list of the best only ("the top 300"). A list of the best gives no percentile.
- Instead of `ratings` it can have `players` and `share_at_least`, such as `{"1500": 0.004}`. The answer is then a range.
- It counts for that ladder only, for the 14 days around `taken`, and with at least 100 players.
- For a sample the answer carries a 95% interval.

If anything is missing there is no percentile, and the answer says why. A rank needs the number of players ranked (`from_rank`).

`from_benchmark` turns the rating shares of `wpa.benchmark` into populations. They are players with a public replay, so a sample and not the ladder.

## Comparing two ladders

`compare` takes players in the same percentile band of their own ladder, by their latest rating, and gives for each ladder:

| | |
|---|---|
| players, games, opponents | how much there is |
| opponent diversity | how many equally common opponents would be as mixed |
| regret | what their choices cost, a mean over players, with a 95% interval that draws players and not games |
| Day 2 | of the players with a verified tournament result, how many reached it |

There is no comparison with fewer than 10 players, 50 games or 20 opponents on either side, or across regulations or match formats. The margin that would matter is given before looking. The answer is one of three: different, alike within the margin, or not told apart. "Not told apart" isn't "the same".

A game is one line of JSON: the four ladder fields, `player`, `opponent`, `rating`, `when`, `regret` and `tournament` (`{"verified": true, "day2": false}` or null). Names are read to count people and never written out. Keep these files out of the repository.

## Not yet

No Champions population is documented, so there is no Champions percentile today. The game shows a rank and a rating, and neither says how many players there are. On Showdown there is only the sample of players with public replays. Until somebody has a documented Champions population, the tool will say "no percentile", and that is the right answer.
