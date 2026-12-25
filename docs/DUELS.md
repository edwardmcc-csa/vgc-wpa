# One against one, counted to the end (#82)

With one Pokemon left on each side the engine asked the win model: what were boards like this worth on average? Now it can count instead. It plays the ending out turn by turn, each play of the one against each play of the other, and values a play by how often it wins.

**Off unless asked:** `--duels` on `python -m wpa.matches` and `python -m wpa.ladder`.

## How it counts

1. The boards after this turn come from the engine's own resolver, as always: damage rolls, critical hits, poison, Leftovers, traps, recoil, a second Protect in a row, Trick Room.
2. From there it opens board after board. Boards that are the same are one (hit points within 2%). The uses left of a move tell boards apart once there are 6 or fewer.
3. After every few boards all of them are solved again. Each is worth what two good players get from it, mixing their plays where it is a guessing game.
4. The next boards opened are the ones that such play reaches most often.
5. It uses at most 60% of the turn's time and at most 1,500 boards. Boards left closed go to the win model.

## Does it know who wins?

Yes. 101 endings from later games (7 to 17 December, no closed ones) that none of the engine's models had learned from, the first turn with one Pokemon each, both sheets known:

| | The win model today | The engine one turn ahead | Counted |
|---|---|---|---|
| Squared error (lower is better) | 0.116 | 0.093 | **0.066** |
| On the right side of 50% | 86% | 88% | **91%** |

Against today's number the error falls by 0.050 (95% interval 0.024 to 0.078), against one turn ahead by 0.027 (0.008 to 0.049).

| The count said | Endings | Won | Today's number said |
|---|---|---|---|
| under 10%, on average 3% | 34 | 0% | 18% |
| 10 to 30%, 15% | 10 | 10% | 30% |
| 30 to 70%, 50% | 9 | 33% | 44% |
| 70 to 90%, 82% | 10 | 90% | 69% |
| over 90%, 97% | 38 | 92% | 79% |

On the 43 endings of the project's own validation games (2 to 6 December) the two are level: squared error 0.144 against 0.143, with a wide range (-0.07 to +0.08). In a few of them the player who should have won made a mistake.

## The known endings

**Toxapex**, 11 turns from an expert's tournament games, with the foe's stats taken as known, as in the count by hand. The engine's own number for the best move is off by up to 58 points there.

| Turn | Best move by hand | By hand | Count |
|---|---|---|---|
| game 4, turn 11 | Baneful Bunker | 72% | 72% |
| game 4, turn 12 | Infestation | 72% | 72% |
| game 5, turn 10 | Baneful Bunker | 34% | 34% |
| game 5, turn 11 | Baneful Bunker | 34% | 34% |
| game 5, turns 12 and 13 | Baneful Bunker | 33% | 33% |
| game 7, turn 9 | Toxic or Baneful Bunker | 31% | 17% |
| game 7, turn 10 | Baneful Bunker | 32% | 31% |
| game 7, turn 11 | Infestation | 32% | 32% |
| game 7, turns 12 and 13 | Baneful Bunker | 33% | 33% |

The one that differs is an ending in which the foe isn't poisoned yet. By hand it attacks every turn. In the count it may also protect.

**Registeel**, the endings of a later video that the count had not seen:

| Turn | Engine today | Count | By hand |
|---|---|---|---|
| Basculegion held in Last Respects, 6 uses left | 35% | 90% | 91% |
| the same, no uses left | 35% | 100% | 100% |
| Mega Golisopod, long | 58% | 63% | 75 to 78% |

The last one is too long for the time a turn has, so it stays between today's number and the full count.

## Also corrected here

A Pokemon with a Choice item whose only move ran out got its other moves back after its first Struggle. It stays held now. This one has no switch.

## What it doesn't do

- **Only from a turn that starts one against one.** Two against one still goes to the win model.
- **The report after a finished game** (`wpa.replay`) doesn't use it yet.
- **Whether the bot wins more with it** is not shown. That needs games on the PC.
- It counts what good play is worth. Against somebody who makes mistakes the real chance is better for the side that is behind.
