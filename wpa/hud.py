"""Provisional Champions HUD observations from the existing OCR text stream."""

import re
from bisect import bisect_right
from collections import defaultdict

CLOCK = re.compile(r"(?<!\d)(0?[0-9]):([0-5]\d)(?!\d)")
HP = re.compile(r"(?<![\d/])([0-9]{1,3})\s*/\s*([1-9][0-9]{2})(?![\d/])")
MENU = re.compile(r"held item|ability|switch in|quit battling|continue battling", re.I)


def countdowns(samples, actions):
    """One anchor per gap between executed actions. Ignore static clocks."""
    gaps = defaultdict(list)
    for ms, ref, text in samples:
        index = bisect_right(actions, ms)
        if index == len(actions) or actions[index] - ms > 60000:
            continue
        match = CLOCK.search(text)
        if match:
            seconds = 60 * int(match[1]) + int(match[2])
            gaps[index].append((ms, ref, seconds))
    anchors = []
    for index, reads in sorted(gaps.items()):
        for i, (start, ref, clock) in enumerate(reads):
            # Require two seconds of countdown supported by at least three frames.
            support = [ref]
            confirmed = False
            for ms, r, value in reads[i + 1 :]:
                delta = ms - start
                if delta > 4500:
                    break
                if (
                    not 0 <= clock - value <= 4
                    or abs(delta - 1000 * (clock - value)) > 1100
                ):
                    continue
                support.append(r)
                if len(support) >= 3 and clock - value >= 2:
                    confirmed = True
                    break
            if confirmed:
                anchors.append(
                    dict(ms=start, refs=support, first_move_ms=actions[index])
                )
                break
    return anchors


def hp_rows(samples, roster, *, names=None):
    """Accept repeated fractions only. Never infer a slot from a shared max HP."""
    slots = defaultdict(list)
    for slot, maximum in roster.items():
        if (
            not re.fullmatch(r"p1:[1-6]", slot)
            or type(maximum) is not int
            or not 100 <= maximum <= 999
        ):
            raise ValueError("Expected p1 roster slots with three-digit max HP")
        slots[maximum].append(slot)
    # A verified nickname/species-to-slot map can identify an HP counter
    # without already knowing its maximum. Match an adjacent full name only.
    names = names or {}
    named = [
        (name, slot)
        for name, slot in names.items()
        if name and re.fullmatch(r"p1:[1-6]", slot)
    ]
    pending = {}
    accepted = {}
    rows = []
    for ms, ref, text in samples:
        if MENU.search(text):
            continue
        for match in HP.finditer(text):
            current, total = map(int, match.groups())
            prefix = text[: match.start()].rstrip()
            matches = {
                slot
                for name, slot in named
                if re.search(r"(?<![\w-])" + re.escape(name) + r"\s*$", prefix, re.I)
            }
            actor = next(iter(matches)) if len(matches) == 1 else None
            if len(matches) > 1 or current > total:
                continue
            if actor is not None and actor in roster and roster[actor] != total:
                continue
            if actor is None and roster and total not in slots:
                continue
            if actor is None and len(slots[total]) == 1:
                actor = slots[total][0]
            key = (actor, total)
            # A dropped leading digit beside a space can look like low HP.
            if re.search(r"\d\s+$", text[: match.start()].split("|")[-1]):
                continue
            last = pending.get(key)
            pending[key] = (ms, ref, current)
            if not last or last[2] != current or not 0 < ms - last[0] <= 1500:
                continue
            prior = accepted.get(key)
            if prior and prior[1] == current and ms - prior[0] < 3000:
                accepted[key] = (ms, current)
                continue
            if (
                prior
                and current
                and ms - prior[0] < 5000
                and str(prior[1]).endswith(str(current))
                and prior[1] != current
            ):
                continue
            accepted[key] = (ms, current)
            ratio = current / total
            rows.append(
                dict(
                    ms=last[0],
                    refs=[last[1], ref],
                    kind="hp",
                    source="ocr",
                    actor=actor,
                    targets=None,
                    turn=0,
                    data=dict(current=current, maximum=total, lower=ratio, upper=ratio),
                )
            )
    return rows


def detect(samples, rows, notes):
    actions = sorted(
        r["ms"]
        for r in rows
        if r["kind"] == "move" and r["data"].get("phase", "executed") == "executed"
    )
    anchors = countdowns(samples, actions)
    windows = []
    for i, anchor in enumerate(anchors):
        end = anchors[i + 1]["ms"] if i + 1 < len(anchors) else samples[-1][0] + 1
        # Stop assigning rows when the next action is too far from the last.
        # A missing clock must not extend the last decision through a long cut.
        last = anchor["first_move_ms"]
        for action in actions[bisect_right(actions, last) :]:
            if action >= end or action - last > 30000:
                break
            last = action
        windows.append([i + 1, anchor["ms"], min(end, last + 30000)])
    hp = hp_rows(samples, notes.get("max_hp", {}), names=notes.get("hp_names"))
    return anchors, windows, hp
