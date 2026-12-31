"""Issue 43: how much of a game comes back from its messages alone.

    python -m wpa.timeline_check GAME.json [--wrong 0.03] [--lost 0.1]

A public Showdown game is written out as the messages its screen would show,
frame by frame, and read back with `wpa.reconstruct`; then every event is held
against the log. `--wrong` spoils that share of the letters of each frame (as
OCR does), `--lost` leaves out that share of the messages.

This tests the reading and the counting of turns. It isn't a test on Champions
footage: the wording is Showdown's copy of the games' text, the turns are given,
and every name is known. docs/ANNOUNCEMENTS.md has the results.
"""

from __future__ import annotations

import argparse
import random
from collections import defaultdict
from collections.abc import Sequence

from wpa.announcements import OPPOSING, STATUS, TERRAIN, WEATHER
from wpa.team_sheets import to_id

HOLD = 3  # frames each message stays, half a second each
SAY = {v: k for k, v in reversed(STATUS.items()) if v}
HEALED = {
    "brn": "{P}'s burn was healed!",
    "par": "{P} was cured of paralysis!",
    "slp": "{P} woke up!",
    "frz": "{P} thawed out!",
    "psn": "{P} was cured of its poisoning!",
    "tox": "{P} was cured of its poisoning!",
}
CANNOT = {
    "flinch": "{P} flinched and couldn't move!",
    "par": "{P} is paralyzed! It can't move!",
    "slp": "{P} is fast asleep.",
    "frz": "{P} is frozen solid!",
    "recharge": "{P} must recharge!",
}
SKY = {
    "sunnyday": "sun",
    "raindance": "rain",
    "sandstorm": "sand",
    "snowscape": "snow",
    "snow": "snow",
}
TEAM_START = {
    "tailwind": "The Tailwind blew from behind {S}!",
    "reflect": "Reflect made {S} stronger against physical moves!",
    "lightscreen": "Light Screen made {S} stronger against special moves!",
    "auroraveil": "Aurora Veil made {S} stronger against physical and special moves!",
}
TEAM_END = {
    "tailwind": "{S}'s Tailwind petered out!",
    "reflect": "{S}'s Reflect wore off!",
    "lightscreen": "{S}'s Light Screen wore off!",
    "auroraveil": "{S}'s Aurora Veil wore off!",
}
LETTERS = "abcdefghijklmnoprstuvwy"

Truth = tuple[int, str, str, object]  # milliseconds, kind, whose, what


def blur(text: str, wrong: float, rng: random.Random) -> str:
    """The text with that share of its letters misread."""
    return "".join(
        rng.choice(LETTERS) if c.isalpha() and rng.random() < wrong else c for c in text
    )


def _effect(raw: str) -> str:
    return to_id(raw.removeprefix("move: ").removeprefix("ability: "))


def frames_from_log(
    log: str,
    viewer: str,
    wrong: float = 0.0,
    lost: float = 0.0,
    rng: random.Random | None = None,
) -> tuple[list[str], dict[str, list], dict]:
    """The frames, what really happened (events, and what was up at each turn's
    start), and the notes a reviewer would have: turns and names."""
    rng = rng or random.Random(43)
    frames: list[str] = [""] * 2
    happened: list[Truth] = []
    fields: dict[int, dict[str, str]] = {}
    turns: list[list[int]] = []
    aliases: dict[str, str] = {}
    slot: dict[str, str] = {}
    active: dict[str, str] = {}
    hud: list[dict] = []
    up: dict[str, str] = {}
    six: dict[str, int] = defaultdict(int)

    def name(ident: str) -> str:
        nick = ident.split(": ", 1)[1]
        return nick if ident[:2] == viewer else OPPOSING + nick

    def side(role: str) -> str:
        return "p1" if role == viewer else "p2"

    def say(text: str, kind: str = "", who: str = "", what: object = None) -> None:
        ms = len(frames) * 500
        if kind:
            happened.append((ms, kind, who, what))
        if rng.random() < lost:
            frames.extend([""] * HOLD)
        else:
            text = text[:1].upper() + text[1:]
            frames.extend(blur(text, wrong, rng) for _ in range(HOLD))
        frames.append("")

    for line in log.split("\n"):
        p = line.split("|")
        t = p[1] if len(p) > 1 else ""
        if t == "turn":
            start = len(frames) * 500
            if turns:
                turns[-1][2] = start
            turns.append([int(p[2]), start, start + 500])
            fields[int(p[2])] = dict(up)
            frames.append("")
        elif t in ("switch", "drag") and len(p) > 3:
            who = name(p[2])
            if who not in slot:
                r = side(p[2][:2])
                six[r] += 1
                slot[who] = aliases[who] = f"{r}:{six[r]}"
            place = side(p[2][:2]) + p[2][2]
            old = active.get(place)
            nick = p[2].split(": ", 1)[1]
            mine = p[2][:2] == viewer
            if not turns:  # the leads: a reviewer sees who stands where
                hud.append(
                    dict(
                        ms=len(frames) * 500,
                        kind="switch",
                        actor=slot[who],
                        data=dict(position=place),
                    )
                )
                frames.append("")
            else:
                if old:
                    gone = old.removeprefix(OPPOSING)
                    say(f"{gone}, come back!" if mine else f"Rival withdrew {gone}!")
                said = f"Go! {nick}!" if mine else f"Rival sent out {nick}!"
                say(said, "switch", slot[who], place)
            active[place] = who
        elif t == "move" and len(p) > 3:
            say(f"{name(p[2])} used {p[3]}!", "move", slot[name(p[2])], to_id(p[3]))
        elif t == "faint":
            who = name(p[2])
            say(f"{who} fainted!", "faint", slot[who], None)
            active.pop(side(p[2][:2]) + p[2][2], None)
        elif t == "-status" and len(p) > 3 and p[3] in SAY:
            who = name(p[2])
            say(SAY[p[3]].replace("{P}", who), "status", slot[who], p[3])
        elif t == "-curestatus" and len(p) > 3 and p[3] in HEALED and p[2][2] in "ab":
            who = name(p[2])
            say(HEALED[p[3]].replace("{P}", who), "status", slot[who], None)
        elif t == "cant" and len(p) > 3 and p[3] in CANNOT:
            who = name(p[2])
            say(CANNOT[p[3]].replace("{P}", who), "cant", slot[who], p[3])
        elif t == "-weather" and len(p) > 2 and "[upkeep]" not in line:
            now = SKY.get(to_id(p[2]))
            if now:
                say(WEATHER[now][0], "field", "weather", now)
                up["weather"] = now
            elif to_id(p[2]) == "none" and up.get("weather"):
                say(WEATHER[up.pop("weather")][1], "field", "weather", None)
        elif t in ("-fieldstart", "-fieldend") and len(p) > 2:
            what, on = _effect(p[2]), t == "-fieldstart"
            if what.endswith("terrain") and what[:-7] in TERRAIN:
                kind = what[:-7]
                text = TERRAIN[kind][0 if on else 1]
                say(text, "field", "terrain", kind if on else None)
                up.pop("terrain", None)
                if on:
                    up["terrain"] = kind
            elif what == "trickroom":
                who = next((x[5:] for x in p if x.startswith("[of] ")), "")
                user = name(who) if who else "Somebody"
                text = (
                    f"{user} twisted the dimensions!"
                    if on
                    else "The twisted dimensions returned to normal!"
                )
                say(text, "field", "trickroom", "on" if on else None)
                up.pop("trickroom", None)
                if on:
                    up["trickroom"] = "on"
        elif t in ("-sidestart", "-sideend") and len(p) > 3:
            what, on = _effect(p[3]), t == "-sidestart"
            if what in TEAM_START:
                r = side(p[2][:2])
                team = "your team" if r == "p1" else "the opposing team"
                text = (TEAM_START if on else TEAM_END)[what].replace("{S}", team)
                say(text, "field", f"{r}-{what}", "on" if on else None)
                up.pop(f"{r}-{what}", None)
                if on:
                    up[f"{r}-{what}"] = "on"
    if turns:
        turns[-1][2] = len(frames) * 500 + 500
    notes = dict(game_id="check", turns=turns, aliases=aliases, hud=hud)
    return frames, {"events": happened, "fields": list(fields.items())}, notes


def check(
    log: str,
    viewer: str = "p1",
    wrong: float = 0.0,
    lost: float = 0.0,
    rng: random.Random | None = None,
) -> dict[str, tuple[int, int, int]]:
    """For each kind of event: read right, read at all, and really there."""
    from wpa.reconstruct import reconstruct
    from wpa.video_import import capture

    frames, truth, notes = frames_from_log(log, viewer, wrong, lost, rng)
    rows = reconstruct(capture(frames, "check", "test"), notes)["events"]
    said: dict[str, list[Truth]] = defaultdict(list)
    for r in rows:
        d = r["data"]
        if r["source"] != "ocr" or r["kind"] == "leave":
            continue
        if r["kind"] == "switch" and not d.get("position"):
            continue  # said to be open, so not a claim
        who = d["key"] if r["kind"] == "field" else r["actor"] or ""
        what = {
            "move": d.get("move_id"),
            "field": d.get("value"),
            "status": d.get("status"),
            "cant": d.get("why"),
            "switch": d.get("position"),
        }.get(r["kind"])
        said[r["kind"]].append((r["ms"], r["kind"], who, what))
    there: dict[str, list[Truth]] = defaultdict(list)
    for x in truth["events"]:
        there[x[1]].append(x)
    out = {}
    for kind in sorted({*said, *there}):
        left, right = list(there[kind]), 0
        for ms, _k, who, what in said[kind]:
            hit = next(
                (x for x in left if abs(x[0] - ms) <= 2000 and x[2:] == (who, what)),
                None,
            )
            if hit:
                left.remove(hit)
                right += 1
        out[kind] = (right, len(said[kind]), len(there[kind]))
    # what is up when a turn starts, from the state after the last event before it
    right = claimed = real = 0
    for turn, up in truth["fields"]:
        start = next(a for t, a, _b in notes["turns"] if t == turn)
        before = [r for r in rows if r["ms"] < start and "state" in r]
        field = before[-1]["state"]["field"] if before else {}
        got = {
            k: v["value"]
            for k, v in field.items()
            if v["expires"] is None or turn < v["expires"]
        }
        right += sum(up.get(k) == v for k, v in got.items())
        claimed, real = claimed + len(got), real + len(up)
    out["field at a turn's start"] = (right, claimed, real)
    return out


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    from wpa.replay import load

    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("games", nargs="+", help="saved public replays")
    p.add_argument("--wrong", type=float, default=0.0)
    p.add_argument("--lost", type=float, default=0.0)
    a = p.parse_args(argv)
    total: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for k, game in enumerate(a.games):
        got = check(load(game)[1], "p1", a.wrong, a.lost, random.Random(k))
        for kind, row in got.items():
            total[kind] = [x + y for x, y in zip(total[kind], row)]
    print(table(total))


def table(total) -> str:
    out = [f"{'':26}{'right':>7}{'read':>7}{'there':>7}{'found':>8}{'wrong':>8}"]
    for kind, (right, said, there) in total.items():
        found = f"{right / there:.1%}" if there else "-"
        bad = f"{(said - right) / said:.1%}" if said else "-"
        out.append(f"{kind:26}{right:>7}{said:>7}{there:>7}{found:>8}{bad:>8}")
    return "\n".join(out)


if __name__ == "__main__":  # pragma: no cover
    main()
