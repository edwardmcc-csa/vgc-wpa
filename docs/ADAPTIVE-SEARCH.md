# A search that spends its time where it matters (issue 12)

The bot can play with it: `--adaptive`, a switch that is **off** (issue 123). This is what
it does, how it was measured, and how to find out whether it wins more.

    python -m wpa.matches --vs twin --format regmd --cores 2 --adaptive
    python -m wpa.ladder --server local --format regmd --team 5 --cores 6 --adaptive

It doesn't go with `--ranker`, which names the order of today's search. When an endgame is
counted (`--duels`) or played out (`--ahead`), that turn keeps today's search. Reviews
have no clock and look at everything, so nothing changes for them.

## What happens in a turn today

The engine plays each of the bot's possible plays out against each of the opponent's
likely replies. One pair takes up to a second, and a turn has 45. In last night's 360
games against the engine (2,396 turns of the bot with more than one play to choose from):

| | Turns | Stopped by the clock | Only the likeliest few seen in full | Plays to choose from | Seen in full |
|---|---|---|---|---|---|
| Turn 1 | 360 | 100% | 99% | 158 | **3** |
| Turns 2 and 3 | 720 | 63% | 48% | 62 | 13 |
| Later | 1,316 | 20% | 17% | 48 | 15 |

(The last two columns are the middle values.)

The search first plays the 12 plays that people make most often out against every reply.
Only then does it look at the others, first against three replies each. If the clock stops
it before that round is over, it picks among those it saw in full. So on turn 1 it mostly
chooses between three plays, and what it saw of the others doesn't count.

## What the prototype does

`wpa/adaptive_search.py`:

1. The likeliest play is played out against every reply. That shows which replies matter.
2. Every other play starts with one pair: against the reply that matters most. Six
   plays at a time, since the engine is quicker with several at once.
3. After every six pairs it asks which plays may still be the best, given how little was
   seen of them. Those get the next pairs. New plays are opened as long as they promise
   more than the ones that are open.
4. The pick is the play with the best value after taking off its margin of doubt.

**On several cores (issue 123).** With batches, all cores wait for the slowest pair of
each batch. Here a core gets its next pair as soon as it is done with the last one, chosen
by all that is known by then. The clock is looked at inside the pairs, so the end of the
time costs only the pairs under way. The record of a turn keeps the plays seen against
every reply (`valued`), those seen against some (`screened`) and whether the clock cut it
short.

**A fault corrected on the way.** Their unlikely replies are drawn, and the same one can
be drawn twice. The prototype counted it once, so up to a tenth of the replies' chance was
missing. The numbers under "What was measured" are from before that.

Two more parts of the ticket:

- **Several ideas of their hidden sets at once.** The search takes any number of them,
  each with its chance (`draw_sheet` draws them from the beliefs of issue 10).
- **A second turn only where it can matter.** The bot's `--two-turns` always plays the
  best three plays on for another turn. `second_turn_plays` names only those that may
  still be the best, and none when one is clear.

## What was measured

@@BOT@@
### The prototype (issue 12)

All positions are from public validation games, one position a game, turn and side drawn
at random. A pick is judged with the opponent's true sheet: its value against every
likely reply, set against the other pick's. The test split was not read. The search's
settings were chosen on other games than the ones reported here.

#### The same seconds in the real engine

71 positions, 40 seconds for each search, on one core (`scripts/clock_search.py`):

| | Today | Prototype |
|---|---|---|
| Plays looked at (middle) | 12 | 29 |
| Pairs played out (middle) | 123 | 129 |
| Same pick | | 44 of 71 |
| Better pick / worse pick | | 18 / 9 |
| Win chance gained a turn | | **+2.7 points** (95% interval +0.7 to +4.9) |
| ... where the clock stopped today's search (48) | | +4.0 points (+1.1 to +7.3) |
| Slowest 10% take at least | 41.7 s | 41.6 s |
| Slowest turn | 43.7 s | **48.2 s** |

The gain comes from a few turns with large differences, in both directions: from 14
points worse to 51 points better. Without that one best turn it is 2.0 points.

#### The same number of pairs

19 positions with every pair written down first (`scripts/search_tables.py`), and both
searches played over them (`scripts/compare_search.py`). What the pick gives up against
the best play there is, in points of win chance:

| Pairs | Today | Prototype | Saved (95% interval) |
|---|---|---|---|
| 36 (a turn 1) | 5.2 | 3.2 | 2.0 (0.2 to 4.2) |
| 72 | 3.6 | 1.7 | 1.9 (0.2 to 4.3) |
| 144 | 3.2 | 1.5 | 1.6 (-0.5 to 4.2) |
| 288 (a turn 2 or 3) | 3.0 | 2.6 | 0.4 (-2.4 to 3.3) |

These tables keep only 8 boards after each pair and use average damage, to be quicker.

#### Several ideas of their sets: no gain seen

On 26 positions with everything played out, so that only the idea of their sets differs:

| The search believes | Gives up |
|---|---|
| the engine's guess today | 2.2 points (0.9 to 3.9) |
| the likeliest whole sets (issue 10) | 2.3 (0.8 to 4.4) |
| those and two drawn ones together | 2.5 (0.8 to 4.6) |

Not knowing their sheet costs about two points a turn. The better guess of issue 10
doesn't show up in the choices here, and several ideas at once cost time without a gain.
26 positions can't rule out a small one.

#### A second turn

In 19 of the 71 positions one play was clear, so the third of the time that
`--two-turns` keeps back could have gone to the search. In 15 only two plays were left.
Whether the second turn then makes the pick better was not measured.

#### Tried and left out

- **Ending the search when nothing seems able to catch up:** it saved half of the pairs
  or more and cost about half a point.
- **Letting today's search count what it saw in part:** a change of a few lines. It helps
  a little at 144 to 288 pairs and not at all on turn 1, where that round isn't reached.

## What is open

- **Win rates.** The gain is in the engine's own win chance, against the replies it finds
  likely. Only games show whether it wins more: the bot against its twin on the PC
  (`docs/TWINS.md`, "The new search"). It goes on for the ladder bot if it clearly wins
  more, and if the PO says so.
- **The judge is the engine.** If it misjudges a position, both searches are judged
  wrongly.

## Run it again

Both write one line a position and carry on where they were stopped.

```
python scripts/clock_search.py --logs battle_logs --seconds 40 --turns 20
python scripts/search_tables.py --logs battle_logs --turns 40 --coarse 8
python scripts/compare_search.py reports/search_tables.jsonl
```
