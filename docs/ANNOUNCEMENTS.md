# What the messages in a recording say (#43)

`wpa.reconstruct` builds a timeline from the text that was read off a recording. It used to understand moves, faints and "It started to rain!". Now it also reads:

| Message about | Becomes |
|---|---|
| burn, poison, paralysis, sleep, freeze, and their cure | the Pokemon's status |
| weather, terrain, Trick Room, Tailwind, Reflect, Light Screen, Aurora Veil: start and end | the field, with the turns it has left |
| a Pokemon called back, withdrawn or sent in | who is on the field, when only one place is empty |
| flinching, full paralysis, sleep, freeze, recharging | why a chosen move never happened |

## How it stays careful

- **Lengths are ranges.** Rain lasts 5 turns, or 8 with a Damp Rock, and the screen doesn't say which. So on the third turn it says 3 to 6 left. On turn 6 it says 0 to 3: it may be over. Its end message settles it.
- **A misread letter is forgiven, a doubtful line isn't guessed.** A line has to be close to one message and clearly closer to it than to any that means something else. The same goes for names and moves.
- **An open place stays open.** After two faints at once it doesn't say who came in where.
- **Chosen and executed are kept apart.** A chosen move is marked `executed`, `another move`, the reason it was stopped, `fainted first` or `not seen`.
- After a turn with nothing in it, nothing is taken as known, as before.

## How well it reads

250 public Reg M-D games (23 and 24 December) were written out as the messages their screen would show, three frames each, and read back. "Found" is the share of what really happened; "wrong" is the share of what it said that didn't. The rules were tuned on 150 other games.

| | Clean text | 3% of letters misread | and 10% of messages missed | 8% misread, 10% missed |
|---|---|---|---|---|
| moves, found | 100% | 99.6% | 88.9% | 87.0% |
| moves, wrong | 0% | 6.2% | 6.4% | 26.9% |
| faints, found | 100% | 99.1% | 89.8% | 81.4% |
| status, found | 100% | 100% | 89.3% | 88.1% |
| field starts and ends, found | 100% | 100% | 90.0% | 91.1% |
| the field at each turn's start, found | 100% | 100% | 88.9% | 90.4% |
| ... wrong | 0% | 0% | 1.8% | 1.9% |
| moves that were stopped, found | 100% | 100% | 88.4% | 89.9% |
| switches with their place, found | 89.9% | 87.9% | 62.8% | 52.9% |

"Wrong" moves with misread text are mostly the same move counted twice.

To measure a game yourself: `python -m wpa.timeline_check GAME.json --wrong 0.03 --lost 0.1`

## What this doesn't show

- **It isn't a test on Champions footage.** The wording is Showdown's copy of the games' English text. If Champions words a message differently, it isn't read.
- The turns and all names were given. In a recording they come from the clock and from a person.
- Hit points and targets are not part of this test. Targets still have to be reviewed.
- English only.
