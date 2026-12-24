# Mechanics certification (#3)

Use the existing resolver_check harness, not a second implementation of Pokemon mechanics. Replay coverage is a screening measure: its tolerance, hidden choices, sampled spreads, HP grid and outcome cap mean that a found board is not proof of exact rules agreement.

## Stage A: replay triage

Freeze regulation, source code, simulator pins, source corpus, model/data manifest and resolver configuration. Keep training and final-test games separate. Run the existing check on a fixed validation sample; then use python -m wpa.mechanics_gate <records.jsonl> --format regmd to report clean matches against all recorded decision points, including skipped points. A clean match is a found outcome with no partial marker and explicit evidence of no cap-induced coarsening. Reasons overlap. This is still approximate, and cannot certify exact mechanics. Check the emitted game/turn counts against the sample manifest so entirely absent games cannot silently improve the rate.

## Stage B: exact differential suite

Built in December 2026 as `wpa.mechanics_diff`. What it does and what it found is below under "The comparison with Showdown"; this is what was asked of it:

For each legal regulation interaction, construct reproducible known-sheet boards, complete actions, and simulator observations. Compare legal actions, ordered events and exact resulting HP/status/boost/field/PP/active identities. For stochastic outcomes, compare enumerated support and probability mass against a trusted rules oracle; do not treat an observed random outcome as proof of the distribution. Verify actual Champions-specific differences on recordings where feasible. Separate approximations used for speed from exact-mechanics tests.

Priority cases: dynamic speed ordering; priority and terrain transitions; pivots and forced switch choice; Shadow Tag, Perish Song and escape paths; multi-target redirection; Choice locks and item removal; Mega abilities; substitute and damage-dependent effects; faint and replacement ordering; end-of-turn timers. Inventory other legal moves, abilities, items and interactions, including those flagged partial in resolver.py. For each case record source, expected outcome, actual outcome, reproduction recipe and severity. Unknown and unsupported interactions cannot pass.

Proposed gates: >=99.99% legal-action agreement and >=99.9% exact state/outcome agreement on a representative independent sample, zero critical known silent failures, probability mass conservation for all tested exact branches. Report sample sizes, confidence intervals, and each interaction family separately. Rare interactions must not be masked by common cases. A zero-failure sample of about 2995 independent observations is needed for a one-sided 95% lower bound of 99.9%; correlated turns do not satisfy independence. Treat these as engineering goals, not achieved results.

## The comparison with Showdown

`wpa.mechanics_diff` plays games between real Reg M-D teams, drawn as often as people bring them, with random legal choices. At the start of each turn the engine reads the position from the log, as it does in a game, and is asked two questions:

1. **What is legal?** The same choices, targets included, as Showdown offers each Pokemon.
2. **What can happen?** Showdown plays the same turn 60 times from the same position. Every board it ends on must be among the engine's: hit points to the last one, status, stages, items, forms, weather, terrain, screens, hazards, and who is in play. How often each comes up is checked too.

The damage roll and critical hits are fixed for a turn, another roll each turn, so that a turn with four attackers can be listed in full. Every other chance stays free. With `--free-rolls` those two are free as well.

A turn passes only if every board is there and the engine marked nothing in it as "not modelled". A turn that is wrong but marked is counted apart from one that is wrong and says nothing. A turn stopped by an error, or too slow, doesn't pass.

    python -m wpa.mechanics_diff --pool TEAMS.json --turns 2500 --first 80001 --out reports/mechanics
    python -m wpa.mechanics_diff --report --out reports/mechanics --teams TEAMS.json
    python -m wpa.mechanics_diff --replay 80012 3 --pool TEAMS.json

The last one shows a single turn, with what the engine had and what Showdown did.

### Results, 23 December 2026

Before: the engine as it was on main, turned on 2,504 turns of 323 games. After: the engine on this branch, on 5,010 turns of 652 games that were not used to find or fix anything (first seeds 80001 and 90001, commit 7918b04).

| | Before | After | 95% interval, after |
|---|---|---|---|
| Turns with every board exact | 58.0% | 98.1% (4,917) | 97.2% to 98.9% |
| Wrong and says so ("not modelled") | 0.6% | 1.6% (81) | |
| Wrong without saying so | 41.5% | 0.24% (12) | |
| Same list of legal choices, per side | 72.8% | 99.68% (9,988 of 10,020) | 99.55% to 99.77% |
| Position read rightly from the log | 98.5% | 99.72% (4,996) | |
| Chances off by more than luck | 53 of 1,385 | 8 of 4,792 (4.8 expected) | |

Read the "before" with care. 809 of its 1,038 silent turns were off by one or two hit points only, from rounding. In 229 turns (9.1%) the engine was wrong by more than that.

Of the 81 marked turns, 46 are Illusion. Of the 32 lists of choices that differ, 30 are on turns with Illusion, where the engine takes Zoroark for the Pokemon it looks like, and 2 are Last Resort offered too early.

The 12 silent turns came from 10 games. The rules behind 9 of those turns were corrected after this sample, so the numbers above are for the engine before those last corrections.

Of the 884 moves, abilities and items people bring, 228 came up on at least 20 turns. They are 95% of what teams carry. The rest were tried less, or not at all, and nothing is claimed for them.

With the damage roll and critical hits free as well, on 229 more turns (30 games, first seed 95001, after those corrections): 212 exact, 15 too slow to list in full, 2 wrong without saying so (Download, and a Focus Sash used up when a hit left one hit point by itself). Both are corrected since.

The engine is about as fast as before: on 103 turns that both could finish, the middle one took 6% longer and all of them together 13% less time.

### What was wrong

Each has a test in `tests/test_md_rules.py`, written from what Showdown does. The ones that touch the most teams:

| Rule | Teams with it |
|---|---|
| Hit points healed or lost at the end of a turn, rounded as Showdown does | nearly all |
| Psychic Fangs and Brick Break break Aurora Veil and the other screens | 5.6%, against the 19% with Aurora Veil |
| Expanding Force hits both foes on Psychic Terrain | 5.5% |
| Stomping Tantrum is twice as strong after a move that failed | 15% |
| Gholdengo's Good as Gold also refuses its partner's status moves | 13% |
| Terrain put up over another terrain | 3% of turns |
| Electric and Misty Terrain only protect Pokemon on the ground | with either terrain |
| A spread move is worked out for both targets before it does anything to one | every spread move |
| Bug Bite, Knock Off through a Disguise, moves that crash, Mortal Spin, Trace, Synchronize, Unnerve, Commander, Illusion's end, and others | under 5% each |

### What still isn't covered

Marked by the engine as "not modelled" when they come up:

- Illusion (0.7% of teams), Healer, Wandering Spirit and Mummy, Future Sight, Endure, Fling, Fickle Beam, Dragon Cheer, two Rounds in one turn, Wonder Room on the turn it is used
- each hit of a two-to-five-hit move, where something answers every hit
- what is left of a substitute that a move has hit, because the log doesn't show it
- twice the damage after Glaive Rush, within one hit point

Known to be wrong without a mark, all rare:

- a Healing Wish that waits past the first Pokemon to come in
- the turns after Wonder Room or Magic Room goes up
- the last Pokemon of both sides falling to Perish Song at once: who wins is right, the winner's last Pokemon is shown as standing
- a Magic Bounce that turns a Parting Shot aimed at one's own partner

The damage calculator lacks about 14 rare species, on 0.09% of teams. A turn with one of them can't be worked out.

### What this does not show

- **Showdown is the reference, not the game.** Where Showdown's Reg M-D rules differ from Champions, the engine is now wrong in the same way. No recording from the game has been compared.
- Random choices reach odd corners more often than people do, and common sequences less often. The share of turns that are right in people's games may be higher or lower.
- Turns of one game aren't independent, so the intervals draw whole games.
- The pinned version of Showdown is the one named in PINNED-VERSIONS.md. A new version needs a new run.

## Gates

| Gate | Asked | Now |
|---|---|---|
| Legal choices | 99.99% | 99.68%. **Not met** |
| Exact outcomes | 99.9% | 98.1%. **Not met**; 99.76% are exact or say that they aren't |
| Critical failures known and silent | none | none that decides a common game; the four above are rare |
| Chances add up to one | all | all tested turns |
| Independent evidence | about 2,995 independent observations without a failure | 652 games, with failures |
| Checked against the real game | where feasible | not done |

## Reg M-D priority differential sample

The VGC-3 follow-up ran 20 deterministic comparisons against the built Reg M-D simulator. The six original grounded cases were retained. All 20 passed locally with no skipped cases.

| Sucker Punch target | Reply | No terrain | Psychic Terrain | Armor Tail on partner |
|---|---|---|---|---|
| Incineroar | Knock Off | Hit | Blocked | Blocked in both fields |
| Incineroar | Swords Dance or Protect | No hit | No hit | No hit in both fields |
| Skarmory | Iron Head | Hit | Hit | Blocked in both fields |
| Skarmory | Protect | No hit | No hit | No hit in both fields |

Each of the five target/reply pairs runs with and without Psychic Terrain and with and without an active ally carrying Armor Tail. Compare every resolver branch against the simulator for hit, remaining terrain duration, damage presence, faint, Attack boost and status on all four active slots. Reject partial branches, negative probabilities and non-unit probability mass. The dedicated Reg M-D workflow builds both dependencies and runs tests/test_md_priority.py.

This is a hand-selected interaction matrix. Damage amounts, roll frequencies, full legal-action sets, final-turn terrain expiry and independent Champions observations remain unverified here. Do not include these 20 cases as independent games in the certification denominator.
