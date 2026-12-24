"""Read upper HUD percentages and propose evidence for postgame review."""

import argparse
import json
import re
from pathlib import Path

from wpa.windows_frames import frames
from wpa.windows_import import messages


def crops(path):
    # Screen order only. Positions do not establish a permanent roster identity.
    for ms, frame in frames(path, full=True):
        for x in (932, 1150):
            yield ms, frame.crop((x - 48, 48, x + 48, 90)).resize((288, 126))


def pairs(path):
    stream = iter(messages(path, samples=crops))
    for ms, left in stream:
        right_ms, right = next(stream)
        if ms != right_ms:
            raise ValueError("Mismatched frame times")
        yield ms, [left, right]


def observe(samples):
    pending = {}
    rows = []
    for ms, strings in samples:
        for pos, text in zip(("p2a", "p2b"), strings, strict=True):
            match = re.fullmatch(r"\s*(100|[1-9]?\d)\s*%\s*", text)
            if not match:
                pending.pop(pos, None)
                continue
            value = int(match[1])
            last = pending.get(pos)
            if last and last[1] == value and 0 < ms - last[0] <= 1100:
                if last[2] is None:
                    rows.append(
                        dict(
                            kind="hp",
                            position=pos,
                            ms=last[0],
                            source="ocr",
                            evidence=[last[0], ms],
                            needs_review=True,
                            data=dict(
                                percent=value,
                                lower=max(0, value - 1) / 100,
                                upper=min(100, value + 1) / 100,
                            ),
                        )
                    )
                    pending[pos] = (ms, value, len(rows) - 1)
                else:
                    pending[pos] = (ms, value, last[2])
            else:
                pending[pos] = (ms, value, None)
    return rows


def suggest(events, rows):
    """Only relate a drop to a single intervening executed move."""
    previous = {}
    hints = []
    for row in rows:
        pos = row["position"]
        before = previous.get(pos)
        previous[pos] = row
        if not before or row["ms"] - before["ms"] > 15000:
            continue
        if row["data"]["upper"] >= before["data"]["lower"]:
            continue
        between = [e for e in events if before["ms"] < e["ms"] <= row["ms"]]
        if any(e["kind"] in ("switch", "faint") for e in between):
            continue
        moves = [
            e
            for e in between
            if e["kind"] == "move" and e["data"].get("phase", "executed") == "executed"
        ]
        if len(moves) != 1 or moves[0].get("targets") is not None:
            continue
        hints.append(
            dict(
                ms=moves[0]["ms"],
                positions=[pos],
                evidence=[before["ms"], row["ms"]],
                needs_review=True,
            )
        )
    return hints


def immunity_hints(events, record):
    """Unsuccessful attacks can expose a target even without HP loss."""
    found = {}
    for event in record["events"]:
        text = event["data"].get("text", "")
        match = re.search(r"doesn't affect ([^.!|]+)[.]", text)
        if not match:
            continue
        ms = int(event["evidence"]["ref"].removeprefix("ms:"))
        actions = [
            e
            for e in events
            if e["kind"] in ("move", "switch", "faint")
            and 0 <= ms - e["ms"] <= 4000
            and e["data"].get("phase") != "selected"
        ]
        if (
            len(actions) == 1
            and actions[0]["kind"] == "move"
            and actions[0].get("targets") is None
        ):
            key = (actions[0]["ms"], match[1].strip())
            found.setdefault(key, []).append(ms)
    return [
        dict(ms=t, target_text=name, evidence=refs, needs_review=True)
        for (t, name), refs in found.items()
        if len(set(refs)) >= 2
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not args.video.is_file() or args.video.suffix.lower() not in {".mp4", ".mov"}:
        parser.error("Choose a local MOV or MP4")
    result = json.loads(args.timeline.read_text(encoding="utf-8-sig"))
    rows = observe(pairs(args.video.resolve()))
    result["opponent_hp"] = rows
    result["target_hints"] = suggest(result["events"], rows)
    if args.report:
        report = json.loads(args.report.read_text(encoding="utf-8-sig"))
        record = report.get("capture", report)
        if record["game_id"] != result["game_id"]:
            parser.error("Report game mismatch")
        result["target_hints"].extend(immunity_hints(result["events"], record))
    with args.output.open("x", encoding="utf8") as out:
        json.dump(result, out, indent=2)
    print(
        len(rows), "HP observations,", len(result["target_hints"]), "possible targets"
    )
