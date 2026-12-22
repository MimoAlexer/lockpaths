"""Measure a bounded path report on a complete synthetic directed graph."""

import argparse
from itertools import islice, permutations
import json
from math import perm
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
MIDDLE = tuple(f"node-{i:02d}" for i in range(10))
VERTICES = ("app", *MIDDLE, "sink")


def fixture() -> bytes:
    rows = ["version = 4"]
    for name in reversed(VERTICES):
        links = [q for q in reversed(VERTICES) if q != name]
        rows.extend(["", "[[package]]", f'name = "{name}"', 'version = "1.0.0"',
                     "dependencies = " + json.dumps(links)])
    return ("\n".join(rows) + "\n").encode("ascii")


def expected(limit: int) -> list[list[str]]:
    paths = (["app", *middle, "sink"] for count in range(len(MIDDLE) + 1)
             for middle in permutations(MIDDLE, count))
    return list(islice(paths, limit))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--emit", action="store_true", help="write the graph instead of timing")
    parser.add_argument("--app", type=Path, help="use the portable application")
    args = parser.parse_args()
    if args.runs < 1 or not 1 <= args.limit <= 1000:
        parser.error("runs must be positive and limit must be in 1–1000")
    raw = fixture()
    if args.emit:
        sys.stdout.buffer.write(raw)
        return
    entry = [sys.executable, "-B", "-S"]
    entry += ["-I", str(args.app.resolve())] if args.app else ["-m", "lockpaths"]
    command = [*entry, "why", "-", "sink", "--root", "app", "--alternatives",
               "--limit", str(args.limit), "--json"]
    wanted = expected(args.limit)
    total = sum(perm(len(MIDDLE), n) for n in range(len(MIDDLE) + 1))
    timings = []
    for index in range(args.runs + 1):
        start = perf_counter()
        report = subprocess.check_output(command, cwd=ROOT, input=raw, timeout=60)
        elapsed = (perf_counter() - start) * 1000
        data = json.loads(report)
        paths = [[p["name"] for p in path] for path in data["paths"]]
        if paths != wanted or not data["truncated"] or data["shortest_count"] != "1":
            raise RuntimeError("unexpected paths or bounds")
        if index:
            timings.append(elapsed)
    print(f"Python {platform.python_version()} | {len(VERTICES)} packages | "
          f"{len(VERTICES) * (len(VERTICES) - 1)} edges | {total:,} simple paths")
    print(f"First {args.limit} | {args.runs} runs | median {median(timings):.1f} ms | "
          f"range {min(timings):.1f} .. {max(timings):.1f} ms | {len(report)} bytes")


if __name__ == "__main__":
    main()
