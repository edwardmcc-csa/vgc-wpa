"""The teams the sparring players (`sparring_players.py`) play, as pool files
for `python -m wpa.matches --pool ... --team 1 --against 2`.

Issue 13 asks for real ladder opponents' teams. The bot never sees a ladder
opponent's full sheet (it is hidden), so these are real teams of the same
kind from the project's pool of the commonest 1500+ strong-player teams
(`reports/bot/pool_regmd.json`), picked as the clearest example of each
archetype by `playstyles.team_tags` and by what the scripted rules need (a
weather setter, a Trick Room user and a Fake Out partner, Tailwind, a Follow
Me user with a setup attacker). Each file holds the bot's team (team 5) first
and the sparring partner's second.

    python -m wpa.sparring_pools [--pool reports/bot/pool_regmd.json]
                                 [--out reports/bot]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

OURS = ("Froslass", "Heatran", "Primarina", "Rillaboom", "Salamence", "Sneasler")

TEAMS = {
    # Torkoal (Drought), Leafeon (Chlorophyll), Farigiraf, Blaziken, Kingambit
    "sun": ("Blaziken", "Farigiraf", "Kingambit", "Leafeon", "Primarina", "Torkoal"),
    # Pelipper (Drizzle), Swampert, Archaludon, Incineroar, Sinistcha, Sneasler
    "rain": (
        "Archaludon",
        "Incineroar",
        "Pelipper",
        "Sinistcha",
        "Sneasler",
        "Swampert",
    ),
    # Tyranitar (Sand Stream), Excadrill (Sand Rush), Salamence, Milotic
    "sand": (
        "Excadrill",
        "Gholdengo",
        "Milotic",
        "Rillaboom",
        "Salamence",
        "Tyranitar",
    ),
    # Ninetales-Alola (Snow Warning), Rillaboom, Heatran, Latias
    "snow": (
        "Greninja-Bond",
        "Heatran",
        "Latias",
        "Ninetales-Alola",
        "Rillaboom",
        "Sneasler",
    ),
    # Farigiraf (Trick Room), Raichu (Fake Out), Kingambit, Sylveon
    "room": (
        "Arcanine-Hisui",
        "Farigiraf",
        "Kingambit",
        "Raichu",
        "Staraptor",
        "Sylveon",
    ),
    # Incineroar (Intimidate, Fake Out, Parting Shot), Audino, Regice
    "balance": ("Absol", "Audino", "Glimmora", "Incineroar", "Regice", "Registeel"),
    # Whimsicott (Tailwind), Gholdengo (Nasty Plot), Regidrago, Basculegion
    "offense": (
        "Basculegion",
        "Gholdengo",
        "Glimmora",
        "Regidrago",
        "Sneasler",
        "Whimsicott",
    ),
    # Clefable (Follow Me) with Gholdengo (Nasty Plot): the most played team
    "setup": ("Clefable", "Gholdengo", "Raichu", "Regidrago", "Registeel", "Rillaboom"),
}


def _find(pool: list[dict], species: tuple[str, ...]) -> dict | None:
    want = sorted(species)
    return next((t for t in pool if sorted(t["species"]) == want), None)


def build(pool_path: Path, out: Path) -> dict[str, Path]:
    """One file per style in `out`, named pool_regmd_sparring_<style>.json."""
    pool = json.loads(Path(pool_path).read_text(encoding="utf-8"))
    ours = _find(pool, OURS)
    if ours is None:
        raise SystemExit(f"the bot's team is not in {pool_path}")
    missing = [s for s, t in TEAMS.items() if _find(pool, t) is None]
    if missing:
        raise SystemExit(f"not in {pool_path}: {', '.join(missing)}")
    Path(out).mkdir(parents=True, exist_ok=True)
    got = {}
    for style, species in TEAMS.items():
        path = Path(out) / f"pool_regmd_sparring_{style}.json"
        pair = [ours, _find(pool, species)]
        path.write_text(json.dumps(pair, indent=1), encoding="utf-8")
        got[style] = path
    return got


def main() -> None:  # pragma: no cover - the command line
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--pool", default="reports/bot/pool_regmd.json")
    p.add_argument("--out", default="reports/bot")
    a = p.parse_args()
    for style, path in build(Path(a.pool), Path(a.out)).items():
        print(f"{style:8s} {path}")


if __name__ == "__main__":  # pragma: no cover
    main()
