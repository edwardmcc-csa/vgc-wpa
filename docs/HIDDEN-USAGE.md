# VGC-98: Current-season hidden-set usage (opt-in)

**Do not put the new numbers in `usage_stats/`.** That folder provides the
spread priors used when the win model was trained. The new artifact contains
only item, move and pre-Mega ability counts, and is loaded only into
`tools.hidden`.

## On the PO's PC (no games played)

With the existing Reg M-D Showdown copy built, the `data_md2/logs` split log
shards and `data_md2/splits.json` present, double click
`scripts/verify_hidden_usage.cmd` from Windows, or run:

```cmd
python -m wpa.hidden_usage build-check
```

This builds `reports/hidden_usage_regmd.json` from the **train** split, then
writes an aggregate old-versus-new report to
`reports/hidden_usage_check.json` from the **validation** split. Both files
are local, ignored by git. The build reports how many training games were
read, how many had both sheets, complete/incomplete Pokemon slots and
distinct species/forms. A held item, each of four moves, and the ability
shown on the sheet count once per complete slot, including an unused bench
Pokemon. A stone holder counts under its Mega form, separate from its
non-Mega counterpart. No raw logs, player identities, ratings, or stat
points are written.

**Each player's team counts once**: the same player with the same six Pokemon
counts the first time only, even if a set was changed later. A few players have
hundreds of games with one team, and counted by the game their sets passed for
what everybody plays. Names are compared in memory and never written. A side
without a name always counts. The build says how many teams it counted and how
many repeats it left out.

In the check a player's team is likewise guessed at in its first validation game
only. A manifest given with `--turns` names the turns itself, so all of them
count.
 No validation or test sheet contributes to the counts;
the split file's SHA-256 must match when checking.

A trained species' numbers replace its stale ones; trained Mega families
replace all old variants to avoid mixing incompatible sample sizes. A family
not present in training falls back to the previous store; the notice about an
older season then says that it is about those Pokemon only. The book still overlays the selected
hidden store, and multicore workers receive the parent turn's exact snapshot.
Known-sheet engines are unchanged.

For the specific 530-turn benchmark, provide a JSON manifest of objects with
`tag`, `turn`, and `role` (p1/p2). Each must belong to the validation split.
This command refuses a requested position that is not in validation:

```cmd
python -m wpa.hidden_usage check --turns reports\validation_530.json
```

Without a manifest all eligible validation turns are counted. Scores:
- non-Mega sheet items with raw species item share <0.5%;
- item accuracy and AV miss rate for unshown items, and mean probability
  assigned to the actual item by the selected variant before the item clause;
- fraction of still-unshown true moves guessed, and unseen ability accuracy.

Each guess sees only the protocol through that turn's start. Actual brought
Pokemon are used only to select scored slots when all four are known; when
the whole four is unknown, all surviving possible sheet slots are counted
and this is disclosed in the position count. The whole validation corpus
or a different 530-turn population is not necessarily the ticket's original
530 turns; use the very same held-out manifest for a direct comparison.
The command writes counts, denominators and threshold checks and exits
nonzero on failure. If AV is absent, AV accuracy is not considered verified.

## On for the ladder bot, off elsewhere

Since 31 December 2026 (the PO's decision) `python -m wpa.ladder` uses these
numbers for Reg M-D by itself, on both servers. `--no-training-hidden-usage`
leaves them out. If the file is missing the run stops before the login and says
how to make it. In local matches and twin experiments the flag stays off unless
it is given:

```cmd
python -m wpa.matches --vs twin --training-hidden-usage --cores 2
python -m wpa.twins play --switches training-hidden-usage --out reports/twins_hidden_usage
```

Matches and ladder accept `--training-hidden-usage FILE` to pin a different
artifact. The ladder's frozen-engine manifest includes the file hash when
enabled. An opponent-book run combines the base with the book as before.

Result of 30 December 2026 on the validation games. "Before" is the counting of
pull request 130, where every game counted.

| | Older season's numbers | Before | Each team once |
|---|---|---|---|
| **Check with each team once** (1,671 teams, 11,709 positions) | | | |
| Unlikely items guessed (at most 5%) | 36.4% | 3.0% | **2.3%** |
| Items right (at least 65%) | 43.5% | 62.9% | **65.03%** |
| Assault Vests missed (at most 20%) | 100% | 23.9% | **17.2%** |
| Moves right | 67.5% | 78.8% | **80.5%** |
| Abilities right | 90.7% | 93.8% | **93.7%** |
| **Check with every game** (2,690 games, 39,852 positions) | | | |
| Unlikely items guessed | 29.4% | 3.7% | 5.8% |
| Items right | 48.7% | 66.7% | 66.1% |
| Assault Vests missed | 100% | 22.5% | 16.1% |

With every game in the check, the unlikely items are over the limit because one
player has 213 of the validation games with one unusual team. Items pass by a hair:
this is a pass, not a comfortable one.

Acceptance gate: at least 530 validation positions, rare-item share ≤5%,
item accuracy ≥65%, AV miss rate ≤20%, and move/ability accuracy not worse
than baseline. Real validation and twin evidence must be reviewed separately.
Passing these metrics neither activates the flag nor grants permission to
play ladder games.
