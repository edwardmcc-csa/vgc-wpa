# Mechanics certification (#3)

Use the existing resolver_check harness, not a second implementation of Pokemon mechanics. Replay coverage is a screening measure: its tolerance, hidden choices, sampled spreads, HP grid and outcome cap mean that a found board is not proof of exact rules agreement.

## Stage A: replay triage

Freeze regulation, source code, simulator pins, source corpus, model/data manifest and resolver configuration. Keep training and final-test games separate. Run the existing check on a fixed validation sample; then use python -m wpa.mechanics_gate <records.jsonl> --format regmd to report clean matches against all recorded decision points, including skipped points. A clean match is a found outcome with no partial marker and explicit evidence of no cap-induced coarsening. Reasons overlap. This is still approximate, and cannot certify exact mechanics. Check the emitted game/turn counts against the sample manifest so entirely absent games cannot silently improve the rate.

## Stage B: exact differential suite (not yet implemented)

For each legal regulation interaction, construct reproducible known-sheet boards, complete actions, and simulator observations. Compare legal actions, ordered events and exact resulting HP/status/boost/field/PP/active identities. For stochastic outcomes, compare enumerated support and probability mass against a trusted rules oracle; do not treat an observed random outcome as proof of the distribution. Verify actual Champions-specific differences on recordings where feasible. Separate approximations used for speed from exact-mechanics tests.

Priority cases: dynamic speed ordering; priority and terrain transitions; pivots and forced switch choice; Shadow Tag, Perish Song and escape paths; multi-target redirection; Choice locks and item removal; Mega abilities; substitute and damage-dependent effects; faint and replacement ordering; end-of-turn timers. Inventory other legal moves, abilities, items and interactions, including those flagged partial in resolver.py. For each case record source, expected outcome, actual outcome, reproduction recipe and severity. Unknown and unsupported interactions cannot pass.

Proposed gates: >=99.99% legal-action agreement and >=99.9% exact state/outcome agreement on a representative independent sample, zero critical known silent failures, probability mass conservation for all tested exact branches. Report sample sizes, confidence intervals, and each interaction family separately. Rare interactions must not be masked by common cases. A zero-failure sample of about 2995 independent observations is needed for a one-sided 95% lower bound of 99.9%; correlated turns do not satisfy independence. Treat these as engineering goals, not achieved results.

## Current status

Stage A reporter and isolated tests added. No actual differential run has been executed in this change. Stage B, source coverage reconciliation, exact test fixtures and certification remain open.
