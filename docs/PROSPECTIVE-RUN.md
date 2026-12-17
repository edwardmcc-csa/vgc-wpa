# Local freeze and correction review

From a clean checkout with initialized submodules, before running any games:

```sh
python -m wpa.freeze_run --models models_v4 --usage usage_stats --team /private/team.txt --search /private/search.json --regulation regmd --main-ref origin/main --out /private/freeze.json
```

Use the actual model directory and complete non-secret search configuration including clock, workers and overrides. Keep the output outside the checkout. Hash the resulting file for the #19 freeze ID. Record any accelerator details separately. This records local refs and supplied inputs, not proof the engine subsequently used them. Never backfill a historical run with current hashes.

For #5 append a manual replacement with a fresh ID, the original turn and supersedes pointing to the current event ID. Pass the audit record to wpa.battle_events.project_capture for a separate effective view. Keep the audit log. A stale edit or turn change raises ValueError. Projection does not infer missing actors or reconstruct battle state.
