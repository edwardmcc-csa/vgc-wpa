# Local freeze and correction review

From a clean checkout with initialized submodules, before running any games:

```sh
python -m wpa.freeze_run --models models_v4 --usage usage_stats --team /private/team.txt --search /private/search.json --regulation regmd --main-ref origin/main --out /private/freeze.json
```

Use the actual model directory and complete non-secret search configuration including clock, workers and overrides. Keep the output outside the checkout. Hash the resulting file for the #19 freeze ID. Record any accelerator details separately. This records local refs and supplied inputs, not proof the engine subsequently used them. Never backfill a historical run with current hashes.

For #5 append a manual replacement with a fresh ID, the original turn and supersedes pointing to the current event ID. Pass the audit record to wpa.battle_events.project_capture for a separate effective view. Keep the audit log. A stale edit or turn change raises ValueError. Projection does not infer missing actors or reconstruct battle state.

## Interpreting the aggregate ladder export

Run `python -m wpa.baseline_export games.jsonl --format regmd --revision REPORT_SHA --out NEW_FILE.json` locally. Supply the exporter revision. Historical rows may come from different engine revisions.

The original crashed_games count includes dropped connections. disconnect_games and other_crash_games split that total using the ladder recorder's drop marker. The export preserves the stored win, loss or undecided outcome. Illegal choices include both invalid and unavailable replies, with separate counts for each. A search stop is distinct from an over-budget decision or a game lost to inactivity. Stale requests are excluded from timing. Do not add these overlapping measures as losses. Check games_with_decision_logs before interpreting zero observed events. No raw errors, player names or decision records are exported.

## The baseline of the PC the bot plays on (#1)

`freeze_run` above needs a checkout without a changed file, and takes one model folder. The PC the bot plays on always has an edited file, and the bot loads three model folders. This writes down what is there, clean or not:

```
python -m wpa.baseline_manifest --out reports\baseline_regmd.json -- wpa.ladder --server showdown --format regmd --team 5 --cores 3 --mega-four --no-answers
python -m wpa.baseline_manifest --check reports\baseline_regmd.json
```

It records the commit; every code file that is not as the commit has it, with its hash; the submodules; hashes of the models, the usage statistics, the damage calculator and the team pool; the run's settings with every default filled in, read from the command line itself; the bot's limits on its own thinking; every installed package; and the machine. The password file and the account's name are left out. The opponent book is noted but not compared, because it grows with every game.

`--check` lists what has changed since, or says that nothing has. A manifest speaks for runs made while it checks clean, and for no earlier one.
