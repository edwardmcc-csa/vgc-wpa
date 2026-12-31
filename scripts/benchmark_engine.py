"""Offline, repeatable VGC-124 benchmark. See docs/ENGINE-BENCHMARK.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from wpa import advise as AD
from wpa import features as F
from wpa import matches as M
from wpa.bot import Deadline, _Stop
from wpa.formats import format_of


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def run(args):
    # psutil is optional for the parity run, required for memory measurement.
    import psutil

    process = psutil.Process()
    peaks = {}

    def memory():
        for p in [process, *process.children(recursive=True)]:
            try:
                rss = p.memory_info().rss
                peaks[p.pid] = max(peaks.get(p.pid, 0), rss)
            except psutil.NoSuchProcess:
                continue

    tools = M.without_rare(M._tools(args.models))
    if args.cores > 1:
        tools = M.with_cores(tools, args.cores, args.models)
    cores = getattr(tools, "cores", None)
    rows = []
    original = F.state_features
    hashes = []

    def observed(*a, **kw):
        row = original(*a, **kw)
        hashes.append(digest(row))
        return row

    # Recording every feature is deliberately separate from the timed run.
    if args.parity:
        F.state_features = observed
    try:
        for item in json.loads(args.manifest.read_text(encoding="utf-8")):
            tag, role = item["tag"], item.get("role", "p1")
            log = Path(item["log"]).read_text(encoding="utf-8")
            log = AD.up_to_turn(log, item["turn"])
            fmt = format_of(tag)
            hashes.clear()
            own = AD._own(tools, fmt, log)
            _, tv, turn, full, _, _ = AD._turn_mixes(tag, log, fmt, own, role, None)
            pairs = [
                (p1, p2)
                for p1, _ in sorted(full["p1"], key=lambda x: -x[1])
                for p2, _ in sorted(full["p2"], key=lambda x: -x[1])
            ]
            start = time.monotonic()

            stop = _Stop(Deadline(args.seconds), lambda: True)

            if args.parity:
                tv.prepare(pairs)
            else:
                for i in range(0, len(pairs), AD.batch_pairs(own)):
                    if stop():
                        break
                    if not tv.prepare(pairs[i : i + AD.batch_pairs(own)], stop):
                        break
                    memory()
            elapsed = time.monotonic() - start
            memory()
            values = tv._value
            rows.append(
                {
                    "tag": tag,
                    "turn": turn,
                    "role": role,
                    "pairs": len(values),
                    "available": len(pairs),
                    "elapsed": elapsed,
                    "pairs_per_second": len(values) / elapsed,
                    "feature_rows": len(hashes),
                    "features": digest(hashes) if args.parity else None,
                    "values": digest(
                        [(repr(k), values[k]) for k in pairs if k in values]
                    )
                    if args.parity
                    else None,
                }
            )
    finally:
        F.state_features = original
        if cores is not None:
            cores.close()
    return {
        "cores": args.cores,
        "parity": args.parity,
        "seconds_per_position": args.seconds,
        "positions": rows,
        "peak_process_rss_bytes": sorted(peaks.values(), reverse=True),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--models", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--cores", type=int, choices=(1, 6), default=1)
    p.add_argument("--seconds", type=float, default=30.0)
    p.add_argument("--parity", action="store_true")
    a = p.parse_args()
    if a.parity and a.cores != 1:
        p.error("feature parity must be recorded on one core")
    M.check_models(a.models)
    a.output.write_text(json.dumps(run(a), indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
