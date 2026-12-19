# Archetype sparring partners (issue 13)

Scripted local opponents for the archetypes the bot meets on the ladder, so its
tests are not run against one kind of opponent. Perish Trap is the Week 20
`--vs perish`; these are the rest of the issue's list.

| `--vs` | plays | team (from the 1500+ pool) | rules in `wpa/sparring_players.py` |
|---|---|---|---|
| `sun` | sun | Torkoal, Leafeon, Farigiraf, Blaziken, Kingambit, Primarina | setter leads; weather up turn 1; a bench setter comes in if it is overwritten |
| `rain` | rain | Pelipper, Swampert, Archaludon, Incineroar, Sinistcha, Sneasler | same |
| `sand` | sand | Tyranitar, Excadrill, Salamence, Milotic, Gholdengo, Rillaboom | same |
| `snow` | snow | Ninetales-Alola, Rillaboom, Heatran, Latias, Greninja-Bond, Sneasler | same |
| `room` | Trick Room | Farigiraf, Raichu, Kingambit, Sylveon, Arcanine-Hisui, Staraptor | room up when down, never re-used while up; Fake Out or redirect partner; fast Pokemon swap for slow bench ones |
| `balance` | balance | Incineroar, Audino, Regice, Registeel, Glimmora, Absol | Fake Out; a hurt Pokemon pivots or leaves (Intimidate first) |
| `offense` | hyper offense | Whimsicott, Gholdengo, Regidrago, Basculegion, Glimmora, Sneasler | Tailwind, Fake Out, spread moves; never Protects or switches unless forced |
| `setup` | protect the queen | Clefable, Gholdengo, Raichu, Regidrago, Registeel, Rillaboom | Follow Me / Rage Powder covers Nasty Plot until +2, then both attack |

Make the pool files (one per style, the bot's team 5 first, the partner's second):

    python -m wpa.sparring_pools

Play one:

    python -m wpa.matches --format regmd --pool reports\bot\pool_regmd_sparring_sun.json --vs sun --team 1 --against 2 --games 40 --workers 2 --cores 3 --mega-four --lead-turns --out reports\sparring_sun --logs battle_logs_bot\sparring_sun

`build\w21\w21_sparring_smoke.cmd` plays one game of each; `w21_sparring_trials.cmd`
plays the rest.

## What this is not

- **The teams are real strong-player teams, not the bot's own ladder
  opponents'.** A ladder opponent's sheet is hidden from the bot, so its full
  sets are not recorded; the pool holds complete sets from the training games.
- **Scripted wins are not evidence of human play.** The rules play the plan,
  not the game (no reading of their own speed tiers, no predicting Protect, no
  Tera or item play beyond what the engine's damage estimate sees). The issue
  and gate 5 of `COMPETITIVE-BENCHMARK.md` ask for the behaviour to be checked
  against independent human games of each archetype; that check is not built.
  Until it is, a result against these players is a result against these
  players.
- The poke_env side (`view_of`, `_orders`, `SparringPlayer`) has no unit test;
  it needs a server. The smoke script plays a game of each first.
