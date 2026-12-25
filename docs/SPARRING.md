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
| `offense` | hyper offense | Whimsicott, Gholdengo, Regidrago, Basculegion, Glimmora, Sneasler | Tailwind, Fake Out, spread moves; no switch unless forced |
| `setup` | protect the queen | Clefable, Gholdengo, Raichu, Regidrago, Registeel, Rillaboom | Follow Me / Rage Powder covers Nasty Plot until +2, then both attack |

**Mixed as people mix it.** In a game each player rolls its own dice
(`MIX` in `wpa/sparring_players.py`): it Protects, leads its weather setter,
and plays its plan's turn-1 move (the weather move, Trick Room, Tailwind,
Follow Me, the setup move, Fake Out) about as often as Reg M-D ladder players
of its archetype did in the fidelity run below. Before this, the players never
Protected and always opened the same way, which people never do: a sparring
partner that always opens the same way is easy to beat and flatters the bot.
Without dice (`plan(style, view)`), the plan is the same every time.

**Recalibrated 20 Dec** from sides rated 1300+ in the corpus and the 30,813
Reg M-D games downloaded since (139 to 2,176 games an archetype), against
what the players did in 40 games each. Fixed: the turn-1 Follow Me rate (4%
from 26 games on 19 Dec; 39% at 1300+). Added: spread moves where the players
used too few (sun, rain, Trick Room, balance, setup) and single-target attacks
where they used too many (hyper offense); switching to a healthy bench
Pokemon (snow, Trick Room, balance, offense, setup); and the weather setter
leaving so it can come back and put its weather back (sun, rain, sand, snow).
Team preview now brings the hardest hitters behind the leads, not the team's
first Pokemon (the balance player had brought Audino, which used status moves
in 46% of its choices where people use 7%).

**Too weak to show progress (25 Dec).** The bot wins 90% or more against seven of
the eight, and 42% against hyper offense. To see whether a change makes the bot
win more, it plays its twin: `docs/TWINS.md`.

Make the pool files (one per style, the bot's team 5 first, the partner's second):

    python -m wpa.sparring_pools

Play one:

    python -m wpa.matches --format regmd --pool reports\bot\pool_regmd_sparring_sun.json --vs sun --team 1 --against 2 --games 40 --workers 2 --cores 3 --mega-four --lead-turns --out reports\sparring_sun --logs battle_logs_bot\sparring_sun

`build\w21\w21_sparring_smoke.cmd` plays one game of each; `w21_sparring_trials.cmd`
plays the rest.

## Smoke run (19 Dec, one game each)

Every player started, led and finished a game with no crash, illegal choice
or timeout, and played its opening as written: Drought, Drizzle, Sand Stream
and Snow Warning set their weather on turn 1; Raichu Fake Out with Farigiraf's
Trick Room on turn 1, then Raichu swapped for Kingambit under the room;
Whimsicott Tailwind on turn 1, Gholdengo and Regidrago spread moves after;
Clefable Follow Me with Gholdengo Nasty Plot on turn 1. The bot won 7 of 8
(lost to sand); one game each says nothing about strength.

One correction came out of it: Audino (no damaging move) switched out at full
health on turn 1, because "the strongest attack" found nothing and the first
legal choice was a switch. A Pokemon with no damaging move now uses a support
move (Helping Hand, a heal, the rest, then Protect).

Seen and left as it is: our Mega Froslass's snow replaced the rain on turn 1
and the rain player had no way to bring it back (Pelipper has no Rain Dance
and no other setter was on the bench). A person might switch Pelipper out and
in again; the rules do not.

## Do they play like people? (`wpa/sparring_fidelity.py`)

The check the issue asks for. People: Reg M-D ladder sides rated 1100+ whose
team `playstyles.team_tags` puts in the archetype (train and validation games;
the test split stays closed; above 1300 most archetypes have too few games).
For each, what it chose: Fake Out, the weather, Trick Room, Tailwind, Follow Me
or a setup move on turn 1 when its leads could; the weather put back after it
was replaced; Trick Room used while its own room was up; and how often it
Protected, switched out, used other status moves or spread moves. Each rate
has a 95% interval counting each game as one draw; a scripted rate inside the
people's interval is "like people", one whose interval does not overlap is
"differs".

    python -m wpa.sparring_fidelity --scripted battle_logs_bot\sparring_w21 --out reports\sparring_w21\fidelity.txt

Add `--fresh reports\md_fresh` to compare with the Reg M-D games downloaded
after the corpus too (`build\w21\w21_fetch_md.cmd`; the corpus holds only
2-6 Dec). They are in no split and independent of the models.

"Like people" here means like ladder players of that archetype in these
measures, not like elite players and not in the choices the measures miss
(targets, timing, predictions).

First run, 19 Dec (people 1100+; scripted: the one-game smoke run, too few to
judge): people Protect in 12-20% of their choices (scripted 0%), lead the
weather setter in 25-49% of games (scripted always), play Trick Room on turn 1
in 41% of room games where a lead has it, Tailwind in 25-28%, Fake Out in
36-54% (scripted always), and put rain back after it is replaced in 47% (the
scripted rain player cannot). These rates are what `MIX` now uses.

## What this is not

- **The teams are real strong-player teams, not the bot's own ladder
  opponents'.** A ladder opponent's sheet is hidden from the bot, so its full
  sets are not recorded; the pool holds complete sets from the training games.
- **Scripted wins are not evidence of human play.** The rules play the plan,
  not the game (no reading of their own speed tiers, no predicting Protect, no
  Tera or item play beyond what the engine's damage estimate sees). The issue
  and gate 5 of `COMPETITIVE-BENCHMARK.md` ask for the behaviour to be checked
  against independent human games of each archetype: `sparring_fidelity`
  does it against ladder players (above), not elite ones.
- The poke_env side (`view_of`, `_orders`, `SparringPlayer`) has no unit test;
  it needs a server. The smoke script plays a game of each first.
