# VGC-100: private player stats in postgame reviews

## Usage

Open sheets list public moves, items, abilities (and sometimes natures), not
your stat points. Give the actual team export for the game:

```sh
python -m wpa.replay GAME.json --player NAME --team my_team.txt
python -m wpa.engine_api GAME.json --player NAME --team my_team.txt --out review.json
```

With a named player, the default is the local `my_team.txt` if available.
Matching uses the sheet species/form, item, ability, move set (order does not
matter), level 50 and visible nature. Exact points must be legal (0–32 each,
at most 66 in total) and have a nature. Missing or inconsistent sets are
reported by Pokémon, and are inferred normally; other matches still apply.
An omitted EV line is treated as unspecified, not a claim of zero investment.
The private sources appear in the text report and in the local review JSON/page.
The public Showdown sheet stays unmodified. The opponent policy, strengthened
reply weights and opposing review use their original public guesses. The
owner's simulated outcomes and WP context use the private evidence. Postgame
advice with private evidence uses one-turn valuation with the public reply
model, not the optional multi-turn/duel/adaptive searches.

## Recording HP without a team paste

Use the existing local video/Windows OCR and reconstruction workflow.
The reconstructed events must refer to the same game ID and the player's
own sheet order (recordings use p1:1 through p1:6 for the recorder, regardless
of their Showdown side). Example HUD notes:

```json
{
  "game_id": "gen9championsvgc2026regmb-123",
  "hp_names": {"Charizard": "p1:3", "Sneasler": "p1:5"}
}
```

These are verified names/slots, **not** guessed max HP. When a name is
adjacent to an exact HP counter, two agreeing OCR frames can identify that
counter. Existing explicitly linked HUD notes work too. An unidentified
counter or conflicting maximum is not attached to a spread. Plain Showdown
percentage HP is never substituted for recording evidence.

```sh
python -m wpa.reconstruct capture.json reconstructed.json --notes hud-notes.json --auto-hud
python -m wpa.replay GAME.json --player NAME --recording-hp reconstructed.json
python -m wpa.engine_api GAME.json --player NAME --recording-hp reconstructed.json --out review.json
```

When a legal maximum is known, the resolver's pinned damage calculator
determines which HP points fit. The other stats, Speed included, follow the
real spreads in the usage statistics that have this HP (and the nature on the
sheet, where it shows one). See "What goes with a known HP" below. Impossible/conflicting readings
are reported and fall back to ordinary inference. An exact matching team
paste takes priority. Missing or ambiguous OCR identification still needs
a reviewed HUD slot association; this ticket is not a new video parser.
The local cache separates different private evidence and public-only reviews.

## What goes with a known HP

The engine keeps at most ten average spreads for a Pokemon. For four in ten
sets none of them has the HP on screen. Until 31 December 2026 one was then
stretched to fit, and every other stat paid the same share. Now the usage file
itself is asked for the spreads that have this HP (`UsageStore.real_spreads`).
Fewer than five of them don't push out an average that has the HP; without any,
an average is stretched as before.

Checked on real spreads of Reg M-A: learned from one usage file, compared with
another (six pairs of three files), only where no average has the HP. How far
off, in stat points (0 to 32 each):

| | Speed | All five other stats together |
|---|---|---|
| Stretched average (before) | 5.6 to 6.2 | 19.7 to 21.4 |
| The same, but Speed left alone | 6.0 to 7.0 | 20.3 to 21.8 |
| **Real spreads with this HP** | **3.7 to 4.5** | **14.3 to 16.9** |

So people who train more HP do train less Speed, and leaving Speed alone would
have been worse.

The 13 streamed games say the same. Every hit and every move order of the two
Pokemon whose HP had been guessed wrong, scored with each rule (the share that
the likeliest spread allows):

| | Guessed, no HP | Stretched average | Speed left alone | **Real spreads** |
|---|---|---|---|---|
| Charizard: 29 hits it dealt | 59% | 59% | 69% | **72%** |
| Charizard: 29 hits it took | 41% | 48% | 48% | **59%** |
| Charizard: 31 move orders | 90% | 100% | 90% | **100%** |
| Sneasler: 8 hits it dealt | 38% | 38% | 38% | **50%** |
| Sneasler: 12 hits it took | 25% | 25% | 25% | **75%** |
| Sneasler: 8 move orders | 50% | 75% | 50% | **75%** |

It is still a guess: only a team paste settles a Speed tie.

## Acceptance and evidence

- Test-first: the original implementation failed the new report assertion
  and all seven original regressions before the implementation commit.
- Synthetic real-calculator checks: 170 HP Charizard and a 50/50 Sneasler
  Speed mirror after matching the known stat points. A real turn setup
  checks that the private resolver has the correct points but the public
  policy inputs and reply-value resolver do not change.
- The streamed 13-game acceptance set, labels/actual team pastes, and
  production model weights are not present in the checkout. Do not claim
  this benchmark ran. On the model PC, run the same saved logs with the
  same models and settings, first without `--player` (public-only), then
  with the player and matching team or reconstructed HP for each game.
  Use separate output directories and `--fresh`. Compare best action
  (`best`) and `vs_best` for each `(role, kind, point)` in the JSONL
  outputs; record every changed pick and the magnitude of the change,
  along with the model version and the evidence source. For recording
  games without sheets, retain the existing closed-sheet baseline rather
  than treating the replay as open-sheet.
- No DEFINITIONS changes, no model retraining/promotion, no ladder games.
