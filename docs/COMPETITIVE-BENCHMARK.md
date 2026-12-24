# Competitive benchmark protocol (#4)

Approved goal: build a sparring partner comparable to verified International Championships Day 2 competitors, not merely a high-rated ladder bot. This protocol is an initial implementation plan; no certification is claimed.

## Historical reference (#2)

The supplied private export covers 223 Reg M-D closed-sheet ladder games, 222 decided: 113 wins, 109 losses, one disconnected game of unknown result. Peak 1519, last recorded 1370. The recorded 1597 turn searches had 450 clock stops. The 1594 scored turn observations have Brier 0.150 (not an independent game sample). These logs span evolving revisions; use only as historical evidence. Keep opponent identities, raw logs, local paths and private files out of the public repo.

## Prospective freeze

Before play, save the commit and clean/dirty status, submodule and dependency pins, exact model and usage-data hashes, regulation, team paste/hash, search flags and clock, hardware, test corpus identifiers and inclusion rules. Never use an evaluation opponent or set for training or tuning; hold out whole sets, opponent identities and team pairings as appropriate. Record all games, including connection failures, forfeits, rejected choices and timeouts; separate infrastructure losses from decision analysis but include them in operational results. Freeze analysis method and thresholds before viewing results. Separate known-sheet BO3, closed-sheet BO1 and scripted tests.

## Gates

1. Reliability: zero known critical silent mechanics failures, legal-action and exact state agreement per MECHANICS-CERTIFICATION.md. Report search completion and quality under fixed hardware and clock.
2. Ladder improvement: target 65% vs 1300–1499 and 50% vs 1500+ (at least 100 decided games per target band, diverse independent opponents; report opponent distribution, repeats, rating period, confidence intervals and disconnects). A 1700+ rating or top 1–2% standing is only a proxy, subject to population and format (see "What a rating stands for"). Evaluate BO3 separately. Do not stop on a lucky run.
3. Tactical suite: at least 90% acceptable decisions on an independent, expert-reviewed set of positions. Allow near-equivalent moves; stratify by preview, switching, speed control, endgame, positioning, uncertainty and risk. Report regret and mechanism of failure, not just exact action match.
4. Human benchmark: plan at least 100 BO3 sets against diverse verified International Day 2 competitors in the same regulation and permitted practice settings. Compare set win rate with 50%; predefine a practically meaningful noninferiority margin (proposed 10 percentage points) and require its one-sided 95% lower bound to exceed 40%. Account for repeated opponents with opponent-clustered uncertainty, report opponent diversity, and increase sample if needed. A nominal 50% point estimate alone is not certification. Obtain product-owner approval for the margin and recruitment plan before running. **100 sets are not enough under the analysis as written: see "How many sets".**
5. Strategic robustness: paired baseline/candidate trials against held-out archetypes (the 30 frozen teams below) and strong human-style policies, balanced team assignment; report per-archetype results and uncertainty. Scripted opponents do not establish human parity.
6. Coaching calibration: measure Brier and calibration by opponent rating, game phase and format on held-out sets, using game/cluster-weighted statistics. Proposed absolute bias <=5 percentage points against 1500+ players. Avoid hindsight; display uncertainty where hidden information or incomplete mechanics matter.

## Next actions

Use the existing ladder and match harnesses; implement immutable manifest and benchmark runner, separate independent test fixtures and scorecards; obtain the full matrix CI result. Historical export is insufficient to validate the exact engine that played each game. Full battle logs or locally generated analysis are still needed for root-cause review. No claims of competitive parity until gates are met.

## Pre-play assignment check

Run `python -m wpa.holdout private-plan.json private-lock.json` before collecting outcomes. The private plan is a JSON array with one object per set. Each has set, opponent, teams (two ordered IDs), archetype and split (development, bo3 or closed). Use stable pseudonyms and canonical team version hashes across all cohorts. Repeat opponents only within one cohort. Recompute to a separate file and compare before scoring. Preserve both files locally with the engine freeze.

The assignment digest binds team order and opponent identities without emitting them. The tool cannot detect aliases or certify the provenance of data. Its strict cohort separation is for this prospective protocol. No participants or actual assignments are included.

## The frozen human games (23 December)

`python -m wpa.benchmark` picks, from the games of 18 to 20 December that no model has learnt from, the ones the engine may be measured on. It writes them once and refuses to write over them. The list holds replay ids and stays local; these counts and the digest are what is fixed.

| | Closed sheet (single games, read with their sheet hidden) | Best of three (open sheets, whole sets) |
|---|---|---|
| Sets or games | 222 games | 708 sets, 1,697 games |
| Players, teams | 216, 246 | 622, 717 |
| Both players 1500+ | 17 | 0 |
| Both 1300 or more, not both 1500+ | 54 | 18 |
| One or both under 1300 | 68 | 524 |
| A rating not shown | 83 | 166 |
| Strict: no player and no team in any training game | 5 | 33 |

Digest: `ae98c4770a89515fdb8987cfe271861aeed4b51789d9998130609df6e38ced41`

Rules: no pairing of two teams that was trained on (DEFINITIONS section 13); no player and no team in both groups; only complete sets. Left out: 2,369 for a pairing trained on, 1,179 sets that share a player or team with the closed-sheet games, 344 incomplete sets, 72 without a result.

**Before every training run** and before scoring, run it again with `--check`. It names any frozen game that changed or whose pairing is now among the training games.

What this set cannot do:

- **It says little about strong play.** 17 games have both players at 1500+, and no set does. Calibration "against 1500+ players" (gate 6) needs more games, held back the same way.
- Nearly all players or teams also appear somewhere in training. The strict group is too small to report alone.
- These days are not untouched. The sparring players' targets (#13) and the count of how often Primarina's teams win (#57) were taken from downloads that include them. No model has seen them.

## Teams the engine has not met

Thirty teams from the frozen games, three for each of ten play styles (`wpa.playstyles`): balance, hard Trick Room, hyper offense, Perish trap, protect-the-queen, rain, sand, snow, sun and Tailwind with Trick Room. None is in a training game or in the bot's pool; the highest rated player's come first. Stat points are not shown on a sheet, so each Pokemon has the spread players use most. Showdown's own checker accepts all 30.

Digest: `834f5d723f8ef8b1eaefca0547486fd79537974548329bc35147b5ac1d7fb230`

Opponents for gate 5 are the engine at its frozen version and the eight sparring players of #13 (`docs/SPARRING.md`). A paired trial plays each team from both sides against the same opponent, with the same number of games for the baseline and the candidate.

## What a rating stands for

A percentile needs everybody's rating, and Showdown does not publish that. Two stand-ins, both for this regulation only:

| Rating | Single-game ladder: players with a public replay, 18–20 Dec (162) | Best-of-three ladder: the same (1,089) |
|---|---|---|
| 1300+ | top 36% | top 7% |
| 1400+ | top 23% | top 2.2% |
| 1500+ | top 9% | top 0.4% |
| 1600+ | top 4% | top 0.1% |

These are players who shared a replay, each at their latest rating, so not a sample of the ladder. The two ladders are not comparable: 1500 is far rarer on the best-of-three ladder.

Showdown's published top list for the single-game ladder, read on 23 December: rank 10 at 1789, rank 50 at 1702, rank 100 at 1666, rank 200 at 1616, rank 300 at 1589. So 1700 means roughly the top 50. A claim should name the rank and the day, not a percentage.

## Who counts as a Day 2 player

Proposed, for the product owner to approve:

1. The organiser's published results list the player in Day 2 of an International Championships in this season or the last one.
2. The player confirms, through a contact those results or their public profile lead to, which account or console profile they will play with.
3. The evidence is kept privately under a pseudonym. Whoever scores the sets sees only the pseudonym.
4. Same regulation, a permitted practice setting, and the player knows they are playing a program and agrees to the use of the result.

A high ladder rating never replaces step 1.

## How many sets

`wpa.human_sets.report` uses a cautious lower bound: it holds even if all sets against one opponent depend on each other. The price is sample size. This is how often a program that is exactly as good as the players (50%) would pass:

| Analysis | Margin | Passes with 100 sets | Sets for an 80% chance |
|---|---|---|---|
| As written | 10 points (above 40%) | 31% | 280 |
| As written | 15 points (above 35%) | 69% | 125 |
| Ordinary interval, one set per opponent | 10 points | 62% | 156 |
| Ordinary interval, one set per opponent | 15 points | 93% | 71 |

Several sets against one opponent hardly help under the first analysis: with two each, 280 becomes 560. A program that wins only 40% passes less than 1% of the time in the first row and about 5% in the third.

Open for the product owner: the margin, the analysis, and with them the number of players to recruit. They must be settled before the first set.
