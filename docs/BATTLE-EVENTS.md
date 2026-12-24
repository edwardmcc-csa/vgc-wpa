# Battle capture envelope v1 — initial contract (#5)

This additive boundary sits before BattleState and the replay engine. It represents observations, not a simulated board or inferred opponent set. DEFINITIONS remains authoritative for WP/WPA. Sources: Showdown protocol, Switch capture, iPhone recording and manual entry.

## Envelope

- version: integer 1; reject unknown versions.
- game_id: stable nonempty capture identifier.
- format: explicit regulation ID, never inferred silently.
- source: showdown, switch, iphone or manual.
- events: chronological array; list order breaks ties within a turn. Turn 0 is preview/start, not an action turn.
- set (optional): set_id, game (1 to 3) and score_entering, or null for a single game. Showdown says the first two; the score is known only for game 1 (0-0) and stays null otherwise. It is never worked out from how this game or a later one ends.

Each event has a unique id, turn, kind, actor (stable team member ID p1:1 through p2:6, or null), targets (array of member IDs, empty for none, null for unknown), data object and evidence object. Actor IDs identify members rather than active slots; a switch or Mega Evolution must not change identity. Adapters must supply the roster mapping before analysis.

Evidence: method (protocol, ocr, vision, manual), confidence in [0,1], ref (line/frame identifier or manual source). Confidence is recognition confidence, not a probability of a battle outcome. Inference belongs in the analysis layer. Raw video should remain local or private; do not commit it.

Initial kinds: preview, turn, switch, move, hp, faint, status, boost, field, item, ability, forme, effect, result, unknown. For move, data.move is a nonempty move identifier. For hp, data.lower and data.upper are inclusive normalized bounds; exact HP can have equal bounds. Percentage and bar estimates remain intervals. A missed event must remain unknown. Do not replace an unknown target with an arbitrary active slot.

A manual correction may cite an earlier event ID using supersedes; preserve both original and correction. In this initial envelope the event turn is chronological recording order; resolving corrections back to the original effective turn is an adapter responsibility, not yet implemented.

## What each kind says

`wpa.battle_events.payload_problems(capture)` lists what is missing or wrong, one line each. A capture with problems is still a valid record of what was seen: `validate_capture` accepts it, so a phone video that caught half a move can be kept. Whoever needs a complete game, such as the engine, asks for the problems first.

| Kind | Must say | May say |
|---|---|---|
| preview, switch | details (species, level, sex) | illusion_possible, mistaken_since (switch) |
| move | move | |
| hp | lower, upper | display |
| status | status (brn, par, ...) | state: set, cured |
| boost | stat with change or to; or cleared (all, own, raised, lowered); or moved (copied, swapped, inverted) | |
| field | field (weather, terrain, room, side, other), name | side, state: start, end, goes on |
| item, ability | item or ability | state: shown, gone |
| forme | forme or stone | lasts (false for one that ends by itself) |
| effect | effect, in words (miss, critical hit, cannot move, ...) | |
| result | | winner, tie |
| unknown | nothing | anything |

After a team preview, an actor or target that was not in it is a problem too.

## The Showdown adapter

    python -m wpa.showdown_events GAME.json --out capture.json
    python -m wpa.showdown_events --check battle_logs_md

The first turns one game into events, the second checks a whole folder of downloaded games. The adapter drops the private half of split messages and reads neither team sheets nor requests. Players' names become p1 and p2; nicknames of Pokemon stay, so captures of other people's games are local files.

- **Who it is.** A Pokemon is matched to the team preview by species, then by forme (Froslass-Mega is the Froslass of the preview). A name that fits none or two of the team stays null.
- **Illusion.** A switch says illusion_possible when the team has a Zoroark or Zorua. When it is revealed, the switch event says since which event it was mistaken. The events in between keep the name that was seen; `wpa.event_board` moves the damage to the right Pokemon from that point on, and no earlier turn changes.
- **HP** is the public percentage plus or minus one point.

`wpa.event_board.boards(capture)` gives the board at the start of each turn: place, HP range, status, forme and fainted.

## How it was checked (23 December, 4,392 Reg M-D games)

- Every battle line of every game became events and came back the same, in the same order: nothing invented and nothing lost. No event is of unknown kind (before: 78,749), and no switch or move is without its Pokemon (before: 4,578). One event lacks its ability, as the log does.
- The boards were compared with the separate parser the win model learns from: 71,284 of its 71,422 positions agree (99.8%). Of the 138 others, 67 have an Illusion Pokemon in the game. Most of the rest are Regenerator: in all 39 cases where the Pokemon later came back in, the log agreed with the events, and the parser had counted the healing twice.
- Four real games run through the round trip in the tests.

## Not covered

- Video. `wpa.read_recording` (docs/RECORDINGS.md) and the phone and Switch paths (#7, #9, #18) write this format but no recording has been compared with the log of the same game, so there is no golden game across sources yet.
- Spread targets. targets holds the target Showdown names; the others hit are in the HP events that follow.
- Correction timing. A manual correction keeps the turn of the event it replaces.
