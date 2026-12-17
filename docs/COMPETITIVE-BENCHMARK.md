# Competitive benchmark protocol (#4)

Approved goal: build a sparring partner comparable to verified International Championships Day 2 competitors, not merely a high-rated ladder bot. This protocol is an initial implementation plan; no certification is claimed.

## Historical reference (#2)

The supplied private export covers 223 Reg M-D closed-sheet ladder games, 222 decided: 113 wins, 109 losses, one disconnected game of unknown result. Peak 1519, last recorded 1370. The recorded 1597 turn searches had 450 clock stops. The 1594 scored turn observations have Brier 0.150 (not an independent game sample). These logs span evolving revisions; use only as historical evidence. Keep opponent identities, raw logs, local paths and private files out of the public repo.

## Prospective freeze

Before play, save the commit and clean/dirty status, submodule and dependency pins, exact model and usage-data hashes, regulation, team paste/hash, search flags and clock, hardware, test corpus identifiers and inclusion rules. Never use an evaluation opponent or set for training or tuning; hold out whole sets, opponent identities and team pairings as appropriate. Record all games, including connection failures, forfeits, rejected choices and timeouts; separate infrastructure losses from decision analysis but include them in operational results. Freeze analysis method and thresholds before viewing results. Separate known-sheet BO3, closed-sheet BO1 and scripted tests.

## Gates

1. Reliability: zero known critical silent mechanics failures, legal-action and exact state agreement per MECHANICS-CERTIFICATION.md. Report search completion and quality under fixed hardware and clock.
2. Ladder improvement: target 65% vs 1300–1499 and 50% vs 1500+ (at least 100 decided games per target band, diverse independent opponents; report opponent distribution, repeats, rating period, confidence intervals and disconnects). A 1700+ rating or top 1–2% standing is only a proxy, subject to population and format. Evaluate BO3 separately. Do not stop on a lucky run.
3. Tactical suite: at least 90% acceptable decisions on an independent, expert-reviewed set of positions. Allow near-equivalent moves; stratify by preview, switching, speed control, endgame, positioning, uncertainty and risk. Report regret and mechanism of failure, not just exact action match.
4. Human benchmark: plan at least 100 BO3 sets against diverse verified International Day 2 competitors in the same regulation and permitted practice settings. Compare set win rate with 50%; predefine a practically meaningful noninferiority margin (proposed 10 percentage points) and require its one-sided 95% lower bound to exceed 40%. Account for repeated opponents with opponent-clustered uncertainty, report opponent diversity, and increase sample if needed. A nominal 50% point estimate alone is not certification. Obtain product-owner approval for the margin and recruitment plan before running.
5. Strategic robustness: paired baseline/candidate trials against held-out archetypes and strong human-style policies, balanced team assignment; report per-archetype results and uncertainty. Scripted opponents do not establish human parity.
6. Coaching calibration: measure Brier and calibration by opponent rating, game phase and format on held-out sets, using game/cluster-weighted statistics. Proposed absolute bias <=5 percentage points against 1500+ players. Avoid hindsight; display uncertainty where hidden information or incomplete mechanics matter.

## Next actions

Use the existing ladder and match harnesses; implement immutable manifest and benchmark runner, separate independent test fixtures and scorecards; obtain the full matrix CI result. Historical export is insufficient to validate the exact engine that played each game. Full battle logs or locally generated analysis are still needed for root-cause review. No claims of competitive parity until gates are met.

## Pre-play assignment check

Run `python -m wpa.holdout private-plan.json private-lock.json` before collecting outcomes. The private plan is a JSON array with one object per set. Each has set, opponent, teams (two ordered IDs), archetype and split (development, bo3 or closed). Use stable pseudonyms and canonical team version hashes across all cohorts. Repeat opponents only within one cohort. Recompute to a separate file and compare before scoring. Preserve both files locally with the engine freeze.

The assignment digest binds team order and opponent identities without emitting them. The tool cannot detect aliases or certify the provenance of data. Its strict cohort separation is for this prospective protocol. No participants or actual assignments are included.
