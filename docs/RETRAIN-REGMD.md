# The Reg M-D models trained again, and compared (issue 56)

**When:** after the runbook's section 49 (`data_md2\done.txt` is there) and after issue 3's
corrected rules are on this computer, with no bot game running. **Double-click**
`training\retrain_regmd.cmd`. It can be stopped; clicked again, it carries on with the
step it was in. Finished steps are remembered in `reports\retrain_regmd\steps`; to do
one again, delete its file there.

| Part | What it does | Where it goes |
|---|---|---|
| 1 | tests; puts the games to compare on apart | `data_md2\compare` |
| 2 | bring, win, choice, lead and forced-switch models, and the win model with their sheet hidden | `models_md2` |
| 3 | the same games' features for the present models, then old against new | `reports\retrain_regmd\comparison.txt` |
| 4 | how strongly players pick their better choices, all and by rating | `models_md2\regmd` |

`models_v4`, `models_v4_avg` and `models_v4_preview` are only read. The bot goes on
playing with them until the product owner decides.

**The comparison** (`wpa.compare_models`) asks both sets of models about the same games:
- the validation games of the new split. The new win model stopped its training by
  them, which favours it a little;
- the days held back, 18 to 20 December, and of those only the games whose pair of
  teams nobody trained on. Nothing was chosen by them. The test split stays closed.

Every difference is paired and has a 95% interval that draws whole sets. The rule is
issue 56's: recommended when the win model's Brier score and log loss are both better on
both groups, with the whole interval on the good side, and no measure over all games is
worse with its whole interval on the bad side. Turns and ratings are printed beside it
and decide nothing.
