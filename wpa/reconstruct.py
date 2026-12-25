"""Build a provisional timeline from a capture and optional timed HUD notes."""

import argparse
import json
import re
from copy import deepcopy
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from wpa.announcements import read
from wpa.battle_events import MON, project_capture
from wpa.hud import detect
from wpa.ocr_score import score

MOVE = re.compile(r"(.+?) us[a-z]d ([^!|]+)(!?)$", re.I)


def nearest(text, names, alike=0.8, clear=0.08):
    """The known name this is a misreading of, or None when none is clearly
    closest."""
    if text in names:
        return text
    if len(text) < 4:
        return None
    close = sorted(
        (
            (SequenceMatcher(None, text.casefold(), n.casefold()).ratio(), n)
            for n in names
        ),
        reverse=True,
    )
    if not close or close[0][0] < alike:
        return None
    return None if len(close) > 1 and close[0][0] - close[1][0] < clear else close[0][1]


@lru_cache(maxsize=1)
def known_moves():
    """Every move's id."""
    path = Path(__file__).resolve().parent.parent / "data" / "moves.json"
    return frozenset(json.loads(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=4096)
def move_id(text):
    """The id of the move this is, or is clearly a misreading of; else ""."""
    return nearest(re.sub(r"[^a-z0-9]", "", text.lower()), known_moves()) or ""


def timestamp(event):
    ref = event["evidence"]["ref"]
    if not re.fullmatch(r"ms:[0-9]+", ref):
        raise ValueError("Expected timestamped evidence in milliseconds")
    return int(ref[3:])


def observations(raw, notes):
    # Postgame only. Later full announcements can disambiguate earlier prefixes.
    rows = []
    aliases = notes.get("aliases", {})
    vocabulary = {e["data"]["move"] for e in raw if e["kind"] == "move"}
    vocabulary.update(notes.get("moves", []))
    names = {name.casefold(): name for name in sorted(vocabulary, reverse=True)}
    for e in raw:
        data = e["data"]
        row: dict = dict(
            ms=timestamp(e),
            kind=e["kind"],
            actor=e["actor"],
            targets=e["targets"],
            refs=[e["id"]],
            turn=e["turn"],
            source=e["evidence"]["method"],
        )
        text = data.get("text", "").split("|")[0].strip()
        actor = data.get("actor_text", "")
        match = MOVE.fullmatch(text)
        said = read(text) if e["kind"] == "unknown" and not match else None
        if e["kind"] != "unknown":
            row["data"] = deepcopy(data)
        elif match:
            actor, fragment, punctuation = match.groups()
            fragment = fragment.strip()
            options = [
                n
                for n in names
                if len(fragment) >= 5 and n.startswith(fragment.casefold())
            ]
            if (
                not punctuation
                and fragment.casefold() not in names
                and len(options) == 1
            ):
                fragment = names[options[0]]
                row["inferred"] = True
            row.update(
                kind="move",
                data={"move": fragment, "actor_text": actor},
                partial=not punctuation,
            )
        elif text.endswith(" fainted!"):
            actor = text.removesuffix(" fainted!")
            row.update(kind="faint", data={"actor_text": actor})
        elif said:
            actor = said.actor
            row.update(kind=said.kind, data={**said.data, "actor_text": actor})
            if said.kind == "switch":
                row["data"]["position"] = None
        else:
            continue
        row["actor"] = row["actor"] or aliases.get(nearest(actor, aliases))
        if row["kind"] == "move" and not row.get("partial"):
            row["data"]["move_id"] = move_id(row["data"]["move"])
        if row["kind"] == "move":
            row["data"]["move"] = names.get(
                row["data"]["move"].casefold(), row["data"]["move"]
            )
        link = notes.get("links", {}).get(e["id"])
        if link:
            for key in ("position", "target_positions", "actor", "targets"):
                if key in link:
                    row[key] = link[key]
            row["hud_link"] = True
        rows.append(row)
    # a misread name is spelled as the same move is elsewhere in the record
    spelled = {}
    for row in rows:
        if row["kind"] == "move" and row["data"].get("move_id"):
            text = row["data"]["move"]
            if re.sub(r"[^a-z0-9]", "", text.lower()) in known_moves():
                spelled.setdefault(row["data"]["move_id"], text)
    for row in rows:
        if row["kind"] == "move" and row["data"].get("move_id") in spelled:
            row["data"]["move"] = spelled[row["data"]["move_id"]]
    for i, note in enumerate(deepcopy(notes.get("hud", []))):
        rows.append({**note, "source": "hud", "refs": [f"hud-{i}"]})
    return sorted(rows, key=lambda r: r["ms"])


def repeated(a, b):
    if a["source"] != "ocr" or b["source"] != "ocr" or a["kind"] != b["kind"]:
        return False
    if b["ms"] - a["ms"] > 1600 or a["turn"] != b["turn"]:
        return False
    if any(
        a.get(k) and b.get(k) and a[k] != b[k]
        for k in ("actor", "targets", "position", "target_positions")
    ):
        return False
    x, y = a["data"], b["data"]
    if a["kind"] in ("field", "status", "cant", "switch", "leave"):
        same = {k: v for k, v in x.items() if k != "actor_text"} == {
            k: v for k, v in y.items() if k != "actor_text"
        }
        one, two = (str(d.get("actor_text", "")) for d in (x, y))
        return same and SequenceMatcher(None, one, two).ratio() >= 0.7
    if a["kind"] not in ("move", "faint"):
        return False
    if x.get("phase") != y.get("phase"):
        return False
    left, right = x.get("actor_text", ""), y.get("actor_text", "")
    if a["actor"] and a["actor"] == b["actor"]:
        left = right  # both are known to be the same Pokemon
    if left != right and all(
        re.fullmatch(r"The opposing [A-Za-z]{3,}", v) for v in (left, right)
    ):
        return False
    if (
        a["kind"] == "faint"
        and left.split()[-1:] == right.split()[-1:]
        and len(left.rsplit(" ", 1)[-1]) >= 4
        and abs(a["ms"] - b["ms"]) <= 600
    ):
        return True
    if left != right and not (
        ("posing" in left and "posing" in right)
        or (min(len(left), len(right)) >= 4 and (left in right or right in left))
        or (
            not (a["actor"] and b["actor"])
            and (a.get("partial") or b.get("partial"))
            and left[:2] == right[:2]
        )
    ):
        return False
    if a["kind"] == "faint":
        return True
    if x.get("move_id") and y.get("move_id"):
        return x["move_id"] == y["move_id"]
    return SequenceMatcher(None, x["move"].lower(), y["move"].lower()).ratio() >= 0.78


def group(rows, windows):
    groups = []
    previous = None
    for row in rows:
        if not row.get("turn"):
            row["turn"] = next(
                (t for t, start, end in windows if start <= row["ms"] < end), 0
            )
        if row["kind"] == "move":
            if row["data"].get("phase", "executed") not in ("executed", "selected"):
                raise ValueError("Expected selected or executed action")
            row["data"]["partial"] = row.get("partial", False)
            row["data"].setdefault("phase", "executed")
        if previous and repeated(previous, row) and row["ms"] - previous["ms"] <= 1600:
            previous["refs"].extend(row["refs"])
            previous["variants"].append(row["data"])
            for key in ("position", "target_positions", "hud_link", "inferred"):
                if row.get(key):
                    previous[key] = row[key]
            if not previous.get("actor"):
                previous["actor"] = row.get("actor")
            if not previous.get("targets"):
                previous["targets"] = row.get("targets")
            if row["kind"] == "move":
                variants = previous["variants"]
                previous["data"] = max(
                    variants,
                    key=lambda d: (
                        sum(v["move"] == d["move"] for v in variants),
                        -int(d.get("partial", False)),
                        len(d["move"]),
                    ),
                )
            continue
        row["variants"] = [row["data"]]
        groups.append(row)
        if row["kind"] != "hp" and (row["kind"] != "status" or row["source"] == "ocr"):
            previous = row
    for row in groups:
        if row["kind"] == "move":
            row["partial"] = row["data"]["partial"]
    return groups


def free_place(row, active, left):
    """Where a Pokemon came in, when the screen doesn't show it: the one place of
    its side whose Pokemon is known to have left. Otherwise None."""
    actor = row.get("actor")
    if not actor:
        return None
    open_ = [p for p in sorted(left) if p[:2] == actor[:2] and p not in active]
    return open_[0] if len(open_) == 1 and actor not in active.values() else None


def begins(row, events, first):
    """The turn an announced effect counts from, and whether that may be one too
    early: a Pokemon sent in after the turn's end starts it for the next one."""
    if not row["turn"]:
        # before the first turn (an ability at the start of the game)
        return (1, 0) if first and row["ms"] < first[1] and first[0] == 1 else (0, 0)
    same = [r for r in events if r["turn"] == row["turn"]]
    before = [r for r in same if r["ms"] < row["ms"]]
    after = [r for r in same if r["ms"] > row["ms"]]
    moved = any(r["kind"] == "move" for r in before)
    came = next((r for r in reversed(before) if r["kind"] in ("switch", "move")), None)
    late = moved and came is not None and came["kind"] == "switch"
    if late and not any(r["kind"] == "move" for r in after):
        fell = any(r["kind"] == "faint" for r in before)
        return (row["turn"] + 1, 0) if fell else (row["turn"], 1)
    return row["turn"], 0


def link_actions(events):
    """What became of each chosen move: "executed", why it wasn't, or "not seen"."""
    for row in events:
        if row["kind"] != "move" or row["data"].get("phase") != "selected":
            continue
        later = [
            r
            for r in events
            if r["turn"] == row["turn"] and r.get("actor") == row.get("actor")
        ]
        done = [
            r
            for r in later
            if r["kind"] == "move" and r["data"].get("phase") != "selected"
        ]
        stopped = [r["data"]["why"] for r in later if r["kind"] == "cant"]
        if not row.get("actor") or not row["turn"]:
            row["outcome"] = "not seen"
        elif done:
            same = done[0]["data"]["move"] == row["data"]["move"]
            row["outcome"] = "executed" if same else "another move"
        elif stopped:
            row["outcome"] = stopped[0]
        elif any(r["kind"] == "faint" for r in later):
            row["outcome"] = "fainted first"
        else:
            row["outcome"] = "not seen"


def reconstruct(record, notes, *, auto_hud=False):
    """Use end-exclusive turn windows. Zero means no observed turn anchor."""
    if notes.get("game_id") != record["game_id"]:
        raise ValueError("HUD notes belong to a different game")
    windows = notes.get("turns", [])
    last = end = 0
    for turn, start, stop in windows:
        if not (type(turn) is int and last < turn and end <= start < stop):
            raise ValueError("Turn windows must be ordered and disjoint")
        last, end = turn, stop
    raw = project_capture(record)["events"]
    rows = observations(raw, notes)
    anchors = []
    inferred = False
    if auto_hud:
        samples = sorted(
            (timestamp(e), e["id"], e["data"].get("text", ""))
            for e in raw
            if e["evidence"]["method"] == "ocr"
        )
        anchors, proposed, hp = detect(samples, rows, notes)
        if not windows and not any(r.get("turn") for r in rows):
            windows = proposed
            inferred = bool(windows)
        rows.extend(hp)
        rows.sort(key=lambda r: r["ms"])
    events = group(rows, windows)
    active, mons, field = {}, {}, {}
    left: set[str] = set()  # places whose Pokemon is known to be gone
    prior_turn = 0
    for row in events:
        kind, d, t = row["kind"], row["data"], row["turn"]
        if t and t < prior_turn:
            raise ValueError("Inconsistent turn anchors")
        if t and prior_turn and t > prior_turn + 1:
            active, mons, field = {}, {}, {}
            left = set()
        prior_turn = t or prior_turn
        actor = row.get("actor")
        if kind != "switch" and not actor:
            actor = active.get(row.get("position"))
        row["actor"] = actor
        if row.get("target_positions") and not row.get("targets"):
            found = [active.get(pos) for pos in row["target_positions"]]
            row["targets"] = found if all(found) else None
        for slot in ([actor] if actor is not None else []) + list(
            row.get("targets") or []
        ):
            if not MON.fullmatch(slot):
                raise ValueError("Expected a roster slot such as p1:1")
        if t:
            for key, item in list(field.items()):
                if item["expires"] is not None and t >= item["expires"]:
                    del field[key]
                elif "until" in item:
                    item["left"] = [max(0, x - t) for x in item["until"]]
        if kind == "switch":
            pos = d["position"]
            if pos is None and row["source"] == "ocr":
                pos = d["position"] = free_place(row, active, left)
                if not pos:
                    row["state"] = deepcopy(dict(active=active, mons=mons, field=field))
                    row["needs_review"] = True
                    continue
            if not actor or not re.fullmatch(r"p[12][ab]", pos) or actor[:2] != pos[:2]:
                raise ValueError("Invalid switch slot")
            if actor in active.values() and active.get(pos) != actor:
                raise ValueError("Duplicate active slot")
            active[pos] = actor
            left.discard(pos)
        elif kind == "faint" and actor:
            left.update(k for k, v in active.items() if v == actor)
            active = {k: v for k, v in active.items() if v != actor}
            mons.setdefault(actor, {}).update(hp=[0, 0], fainted=True)
        elif kind == "leave" and actor:
            left.update(k for k, v in active.items() if v == actor)
            active = {k: v for k, v in active.items() if v != actor}
        elif kind == "hp" and actor:
            lo, hi = d["lower"], d["upper"]
            if not 0 <= lo <= hi <= 1:
                raise ValueError("Invalid HP range")
            mons.setdefault(actor, {})["hp"] = [lo, hi]
        elif kind == "status" and actor:
            mons.setdefault(actor, {})["status"] = d["status"]
            if d["status"] is None:
                del mons[actor]["status"]
        elif kind == "field":
            key = d["key"]
            duration = d.get("duration")
            if duration is not None and (type(duration) is not int or duration < 1):
                raise ValueError("Invalid duration")
            if d.get("value") is None:
                field.pop(key, None)
            elif d.get("lasts"):
                start, slack = begins(row, events, windows[0] if windows else None)
                lo, hi = d["lasts"]
                until = [start + lo, start + hi + slack]
                field[key] = dict(value=d["value"], expires=until[1] if start else None)
                if start:
                    field[key].update(until=until, left=[x - max(t, 1) for x in until])
            else:
                expires = (
                    t + duration + int(d.get("after_residual", False))
                    if t and duration
                    else None
                )
                field[key] = dict(value=d["value"], expires=expires)
        row["state"] = deepcopy(dict(active=active, mons=mons, field=field))
        if inferred and t:
            row["turn_source"] = "decision_clock"
        row["needs_review"] = (
            inferred
            or not t
            or row["source"] == "ocr"
            or (kind == "move" and (not actor or row.get("targets") is None))
        )
    link_actions(events)
    turns = {t for t, _, _ in windows} | {r["turn"] for r in events}
    return dict(
        game_id=record["game_id"],
        events=events,
        clock_anchors=anchors,
        inferred_turns=inferred,
        missing_turns=sorted(set(range(1, max(turns, default=0) + 1)) - turns),
    )


def errors(events, labels):
    """Score OCR-only announcements against ordered [ms, value] pairs by kind."""
    reports = {}
    for kind, truth in labels.items():
        if kind not in {"move", "faint", "field"}:
            raise ValueError("Only move, faint and field OCR are scored")
        predictions = []
        for row in events:
            if row["kind"] != kind or row["source"] != "ocr":
                continue
            d = row["data"]
            if d.get("phase") == "selected":
                continue
            value = d.get("move") or d.get("value") or kind
            predictions.append(
                dict(
                    kind="move",
                    data=dict(actor_text=kind, move=value),
                    evidence=dict(method="ocr", ref=f"ms:{row['ms']}"),
                )
            )
        reports[kind] = score(
            {"events": predictions}, [(ms, kind, v) for ms, v in truth], 2000
        )
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument(
        "--auto-hud",
        action="store_true",
        help="Estimate turns and read repeated HP fractions",
    )
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    record = report.get("capture", report)
    notes = (
        json.loads(args.notes.read_text(encoding="utf-8-sig"))
        if args.notes
        else {"game_id": record["game_id"]}
    )
    result = reconstruct(record, notes, auto_hud=args.auto_hud)
    if args.auto_hud:
        print("Decision windows detected", len(result["clock_anchors"]))
        print(
            "Turn source",
            "estimated from clock"
            if result["inferred_turns"]
            else "provided or unknown",
        )
        for event in result["events"]:
            ms = event["ms"]
            d = event["data"]
            label = d.get("move", event["kind"])
            if "current" in d and "maximum" in d:
                label = f"HP {d['current']}/{d['maximum']}"
            timecode = f"{ms // 60000}:{ms // 1000 % 60:02}"
            print(
                timecode, f"T{event['turn'] or '?'}", event.get("actor") or "?", label
            )
    if args.labels:
        labels = json.loads(args.labels.read_text(encoding="utf-8-sig"))
        if labels["game_id"] != result["game_id"]:
            parser.error("Reference game mismatch")
        result["scores"] = errors(result["events"], labels["by_kind"])
        print(result["scores"])
    with args.output.open("x", encoding="utf8") as out:
        json.dump(result, out, indent=2)
    print(len(result["events"]), "observations.")
    print("Unassigned observations", sum(not r["turn"] for r in result["events"]))
    print("Known turn gaps", result["missing_turns"])
