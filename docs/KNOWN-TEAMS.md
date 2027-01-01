# A team at preview that was seen before (issue 103)

**On for the ladder bot in Reg M-D since 1 January 2027** (the PO's decision),
`--no-known-teams` turns it off. Local games have it with `--known-teams`.

Teams get published and copied, often with the same sets. With `--known-teams` the
guess at a hidden sheet looks the six Pokemon up among the teams of the training
games. When another player brought the same six, the sets they had become more likely.

## How it works

- **A match is no proof.** From the training games (each player's team against the
  same six of the others) it learns how often a match is a copy, and how often a copy
  keeps a Pokemon's whole set or only its item.
- **The game decides.** A teammate that shows something else speaks against a copy, one
  that fits speaks for it. Of several known versions the one that fits counts. A set
  that the game contradicts is dropped, and a set nobody was seen with keeps a share.
- **Also at team preview,** where the leads and the four are chosen. Six that are not
  known leave everything as it was.
- A player of the opponent book is left to the book, as with the whole sets.
- The file holds teams and how many players had them, and no names.

## What it learned from 25,163 games

5,884 different teams, 667 of them with more than one player. A copy keeps the whole
set 79% of the time and only the item 15%. A match is a copy 50% of the time when one
player had the six, 57% with two, 70% with three to five and 89% with six or more.

## What it is worth

Held-out games with open sheets, their sheet hidden, in the games with a known six.
Ranges are 95%, with whole best-of-three sets drawn again.

| Players who are not in the training games: 216 of 617 teams known | Before | With it | Gain |
|---|---|---|---|
| Hidden items right, at preview | 69.8% | 85.7% | +16.0 (11.6 to 21.3) |
| Hidden moves right, at preview | 85.5% | 92.0% | +6.5 (4.5 to 8.5) |
| Hidden items right, all turns | 69.6% | 85.1% | +15.6 (10.8 to 21.3) |
| Hidden moves right, all turns | 85.3% | 91.9% | +6.6 (4.8 to 8.6) |

With all held-out players 81% of the teams are known and the items go from 67% to 92%.
Most of these players are in the training games themselves, with the same team. Some of
the ladder's players are too, so the gain there lies between the two; the table above is
the careful figure. In the bot's 222 ladder games of December, 58% of the opposing six had
been seen before with somebody else.

**Not measured:** whether the bot wins more. Knowing the whole real sheet wins 58%, so a
part of it in about half of the games is too little for games against the twin to show.

## Use

    python -m wpa.known_teams build
    python -m wpa.known_teams check
    python -m wpa.matches --vs twin --whole-sets --known-teams

`build` takes about ten seconds and writes `reports/teams_regmd.json`; `check` takes
about ten minutes. It needs the whole sets, which the ladder bot has on: `--no-whole-sets`
leaves the known teams out too. If the file is missing, a ladder run stops before the
login and says how to make it. Build it again after new games have been read in.
