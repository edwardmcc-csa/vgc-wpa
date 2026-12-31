"""Private spread evidence for *local postgame* reviews (VGC-100).

Keep it apart from public showteam lines: the public policy, public analysis,
and opponent-side strengthened reply model must not see the private numbers.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace

from wpa.spreads import CAP, STATS, TOTAL, Spread, _damage_mon, priors_for, profiles
from wpa.team_sheets import SheetMon, sheets_from_log, to_id

PREFIX = "|wpaownstats|"
IMPOSSIBLE = "recording HP impossible; inferred"
ENOUGH = 5.0  # real spreads with that HP (their weight) that beat an average with it


def read(log: str) -> dict | None:
    return next(
        (
            json.loads(x[len(PREFIX) :])
            for x in log.splitlines()
            if x.startswith(PREFIX)
        ),
        None,
    )


def strip(log: str) -> str:
    return "\n".join(x for x in log.split("\n") if not x.startswith(PREFIX))


def cache_suffix(log: str) -> str:
    data = read(log)
    if data is None:
        return ""
    # Separate public-only, alternate team and corrected recording reviews. "own2":
    # a known HP takes real spreads since 31 December, older reviews with one don't.
    return ("-own2-" if data["hp"] else "-own-") + hashlib.sha256(
        json.dumps(data, sort_keys=True).encode()
    ).hexdigest()[:20]


def _same_set(mon: SheetMon, paste: Mapping) -> bool:
    return (
        mon.species == to_id(paste["species"])
        and mon.item == to_id(paste["item"])
        and mon.ability == to_id(paste["ability"])
        and set(mon.moves) == {to_id(m) for m in paste["moves"]}
        and (not mon.nature or to_id(mon.nature) == to_id(paste["nature"]))
        and paste["level"] == 50
    )


def _recording_hp(recording: Mapping, count: int) -> tuple[dict, list]:
    """Reconstructed capture slots are the recorder's own p1 sheet order.

    Accept an explicitly identified HUD reading, or a repeated OCR fraction
    with an identified slot. Conflicting readings cannot identify a spread.
    Neither percentages nor an unidentified/foreign slot are measurements.
    """
    totals: dict[int, set[int]] = {}
    for e in recording.get("events", ()):
        actor = e.get("actor") or ""
        if e.get("kind") != "hp" or not re.fullmatch(r"p1:[1-6]", actor):
            continue
        i = int(actor[-1]) - 1
        if i >= count:
            continue
        data = e.get("data", {})
        maximum, current = data.get("maximum"), data.get("current")
        if (
            type(maximum) is not int
            or type(current) is not int
            or not 0 <= current <= maximum
            or not 100 < maximum <= 999
            or e.get("source") not in ("hud", "ocr")
            or (e["source"] == "ocr" and len(set(e.get("refs", ()))) < 2)
        ):
            continue
        totals.setdefault(i, set()).add(maximum)
    return (
        {str(i): next(iter(v)) for i, v in totals.items() if len(v) == 1},
        [i for i, v in totals.items() if len(v) != 1],
    )


def annotate(
    log: str, role: str, team: str | None, recording: Mapping | None = None
) -> str:
    """Bind private input to matching public sets, without editing either sheet."""
    from wpa.replay import parse_team, sheet_names

    base = strip(log)
    sheets = sheets_from_log(base)
    mons = sheets[role]
    names = sheet_names(base)[role]
    data: dict = dict(
        role=role,
        exact={},
        hp={},
        warnings=[],
        names=names,
        species=[m.species for m in mons],
    )
    if team:
        pasted = parse_team(team)
        for i, mon in enumerate(mons):
            hits = [p for p in pasted if _same_set(mon, p)]
            if len(hits) != 1:
                data["warnings"].append(f"{names[i]}: team paste mismatch; inferred")
                continue
            p = hits[0]
            sps = [p["evs"].get(k, 0) for k in STATS]
            if (
                not p["evs"]
                or not p["nature"]
                or any(not 0 <= x <= CAP for x in sps)
                or sum(sps) > TOTAL
            ):
                data["warnings"].append(
                    f"{names[i]}: no valid stat points in team paste; inferred"
                )
                continue
            data["exact"][str(i)] = dict(sps=sps, nature=p["nature"])
    if recording is not None:
        hp, conflicts = _recording_hp(recording, len(mons))
        data["hp"] = {i: v for i, v in hp.items() if i not in data["exact"]}
        data["warnings"].extend(
            f"{names[i]}: conflicting recording HP; inferred" for i in conflicts
        )
    # Put the annotation with the sheets (and before every turn) without
    # introducing a new decision block. It is removed before public analysis.
    lines = base.split("\n")
    i = max(i for i, x in enumerate(lines) if x.startswith("|showteam|")) + 1
    lines.insert(i, PREFIX + json.dumps(data, separators=(",", ":")))
    return "\n".join(lines)


def _for(log: str, role: str, sheets: Mapping) -> dict | None:
    data = read(log)
    if (
        data is None
        or data["role"] != role
        or data["species"] != [m.species for m in sheets[role]]
    ):
        return None
    return data


def sheets_for(log: str, role: str, sheets: Mapping) -> dict:
    """The owner's sheet, enriched only for that owner's review."""
    data = _for(log, role, sheets)
    if data is None:
        return dict(sheets)
    return {
        **sheets,
        role: tuple(
            replace(
                m,
                sps=tuple(data["exact"][str(i)]["sps"]),
                nature=data["exact"][str(i)]["nature"],
            )
            if str(i) in data["exact"]
            else m
            for i, m in enumerate(sheets[role])
        ),
    }


def _with_hp(
    real: Mapping[str, float], nature: str, allowed: set[int]
) -> tuple[list[Spread], float]:
    """The real spreads (`UsageStore.real_spreads`) with this nature, where known,
    and an HP that fits, as candidates; and their weight."""
    fits = {}
    for key, weight in real.items():
        name, _, points = key.partition(":")
        sps = [int(x) for x in points.split("/")]
        if (
            weight > 0
            and len(sps) == 6
            and sps[0] in allowed
            and max(sps) <= CAP
            and sum(sps) <= TOTAL
            and (not nature or name.lower() == nature)
        ):
            fits[key] = weight
    if not fits:
        return [], 0.0
    return [s for s in profiles(fits) if s.sps[0] in allowed], sum(fits.values())


def hp_candidates(
    mon: SheetMon,
    candidates: Sequence[Spread],
    maximum: int,
    dex,
    calc,
    real: Mapping[str, float] | None = None,
) -> list[Spread]:
    """Condition a prior on exact HP, using the resolver's calculator rules.

    `real`: the spreads players gave this Pokemon. Those with this HP say what
    goes with it, Speed included; the candidates are averages and mostly have
    another HP. Without any, a candidate that has it; without that too, project
    the candidates onto legal points with the required HP (unknown other stats
    remain guesses, not exact evidence). Impossible readings return no
    candidates so the review can warn/fallback.
    """
    if not candidates:
        return []
    requests = [
        {
            "op": "stats",
            "mon": _damage_mon(
                mon,
                {},
                Spread("serious", (n, 0, 0, 0, 0, 0), 1.0),
                dex,
                ("hp",),
                lambda _: 1.0,
            ),
        }
        for n in range(CAP + 1)
    ]
    allowed = {
        n for n, r in enumerate(calc.run(requests)) if r["stats"]["hp"] == maximum
    }
    if not allowed:
        return []
    kept = [s for s in candidates if s.sps[0] in allowed]
    known, weight = _with_hp(real or {}, to_id(mon.nature), allowed)
    if known and (weight >= ENOUGH or not kept):
        kept = known
    if not kept:
        # Preserve as much of each usage spread as possible. If raising HP
        # requires freeing points, reduce other stats proportionally; do not
        # pretend to know their new allocation.

        for s in candidates:
            for n in sorted(allowed):
                other = s.sps[1:]
                scale = min(1.0, (TOTAL - n) / max(1, sum(other)))
                scaled = tuple(x * scale for x in other)
                # Largest remainder, tied in stat order. Under-invested sets
                # need not spend all 66 points.
                pts = [int(x) for x in scaled]
                remaining = round(sum(scaled)) - sum(pts)
                for j in sorted(range(5), key=lambda j: (pts[j] - scaled[j], j))[
                    :remaining
                ]:
                    pts[j] += 1
                kept.append(
                    Spread(
                        s.nature,
                        (n, pts[0], pts[1], pts[2], pts[3], pts[4]),
                        s.weight / len(allowed),
                    )
                )
    total = sum(s.weight for s in kept)
    return [replace(s, weight=s.weight / total) for s in kept]


def real_from(store, tag: str, log: str) -> Callable[[SheetMon, object], Mapping]:
    """Asks the usage statistics for a Pokemon's real spreads, for `review_priors`
    (nothing from a store that has only the candidates)."""

    def ask(mon: SheetMon, dex) -> Mapping:
        real = getattr(store, "real_spreads", None)
        return real(tag, strip(log), mon, dex) if real is not None else {}

    return ask


def review_priors(
    log: str,
    role: str,
    sheets: Mapping,
    usage: Mapping,
    dex,
    calc,
    real: Callable[[SheetMon, object], Mapping] | None = None,
) -> tuple[dict, list[str]]:
    """Private starting beliefs, and warnings for HP no legal spread explains.
    `real`: `real_from` the usage statistics."""
    prior = priors_for(sheets, usage, dex)
    data = _for(log, role, sheets)
    warnings = []
    if data is not None:
        for slot, maximum in data["hp"].items():
            i = int(slot)
            key = (role, i)
            mon = sheets[role][i]
            seen = real(mon, dex) if real is not None else None
            got = hp_candidates(mon, prior[key], maximum, dex, calc, seen)
            if got:
                prior[key] = got
            else:
                warnings.append(f"{data['names'][i]}: {IMPOSSIBLE}")
    return prior, warnings


def notes(log: str, role: str, warnings: Iterable[str] = ()) -> list[str]:
    """What the review says about its private evidence. `warnings`: what came up
    while it was used (`review_priors`), each said once; a reading that no legal
    spread explains was ignored, so it is not listed as evidence."""
    data = read(log)
    if data is None or data["role"] != role:
        return []
    names = data["names"]
    warnings = list(dict.fromkeys(warnings))
    used = {
        i: hp
        for i, hp in data["hp"].items()
        if f"{names[int(i)]}: {IMPOSSIBLE}" not in warnings
    }
    lines = []
    if data["exact"]:
        lines.append(
            "Own stat points from team paste: "
            + ", ".join(names[int(i)] for i in data["exact"])
            + "."
        )
    if used:
        lines.append(
            "Own recording HP evidence (constrains legal spreads): "
            + ", ".join(f"{names[int(i)]} {hp} HP" for i, hp in used.items())
            + "."
        )
    return lines + data["warnings"] + warnings
