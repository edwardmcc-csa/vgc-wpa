# VGC-124 engine throughput
Run offline, on the same machine, pinned models, pinned calculator and Showdown copies,
and identical validation logs on both revisions. No ladder battles are involved.

Prepare a JSON manifest of positions (each `log` is a file containing a raw
Showdown protocol log, `tag` identifies the original battle):
```json
[
  {"tag": "gen9championsvgc2026regmdbo3-2723356241", "log": "validation/game.log", "turn": 2, "role": "p1"}
]
```

Copy `scripts/benchmark_engine.py` into the baseline checkout too. Install
`psutil` in the environment with the engine dependencies and build all four
pinned data copies per the runbook. Use the same manifest and model folder,
and set `PYTHONHASHSEED=0` in both shells. For parity use at least 200 validation
positions across M-A through M-D. This resolves **all** offered pairs; plan a
long run. Neither timing nor process RSS from this instrumented run is a
performance result. Compare `positions` identity, `available`, `pairs`,
`feature_rows`, `features` and `values` exactly between the two output files.
Digest differences are failures, not tolerances.

```bash
python -m scripts.benchmark_engine validation-200.json --models models_v4 --parity --output parity.json
python -m scripts.benchmark_engine turns-8.json --models models_v4 --cores 1 --seconds 30 --output one.json
python -m scripts.benchmark_engine turns-8.json --models models_v4 --cores 6 --seconds 30 --output six.json
```

For throughput, use the same eight representative turns, and compare total
completed pairs in the same turn budgets. Repeat runs with no other load.
The script uses engine deadline checks, and reports actual elapsed time and
completed pairs (including any partial batch that completed). RSS is sampled
after each completed batch, includes parent and calculator child processes,
and is not a continuous high-water mark; verify individual worker high-water
RSS externally as well before asserting the six-core memory criterion.

## Initial implementation evidence

The failing regression counts roster preparation on four deterministic
feature rows; the golden feature hash is unchanged. An independent
base-versus-branch run using real pinned dexes and damage calculators across
311 decision points from the checked-in Reg M-A/M-B/M-D replay fixtures
(default spreads, no fitted models) gave identical serialized feature rows.
Warm feature-only timing was about 0.536 s versus 0.400 s (1.34x); this
is not the required full pair throughput benchmark. This checkout lacks
the trained models and validation corpus. The all-format pair parity,
1.5x full-engine target, and six-worker RSS gate remain unverified.
