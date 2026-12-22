"""Exercise minimum first-hop selections on synthetic cyclic lockfiles."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def paired_graph(groups: int) -> bytes:
    """Two possible entries per pair, one mandatory branch and a return to root."""
    lines = ["version = 4"]

    def package(name, children):
        lines.extend(["[[package]]", f'name = "{name}"', 'version = "1.0.0"',
                      "dependencies = " + json.dumps(children)])

    branches = [f"{letter}{i:06d}" for i in range(groups) for letter in "ab"]
    package("app", ["app", "hub", "engine", *branches])
    for i in range(groups):
        a, b = branches[2 * i:2 * i + 2]
        package(a, [b])
        package(b, [a, "hub"])
    package("engine", ["hub"])
    package("hub", ["app", "tile"])
    package("tile", [])
    return ("\n".join(lines) + "\n").encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groups", type=int, default=1024, help="number of independent pairs")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--app", type=Path, help="run the portable application")
    parser.add_argument("--emit", action="store_true", help="print the synthetic lockfile and exit")
    args = parser.parse_args()
    n = args.groups
    if min(args.runs, n) < 1:
        parser.error("groups and runs must be positive")
    fixture = paired_graph(n)
    if args.emit:
        sys.stdout.buffer.write(fixture)
        return
    entry = [sys.executable, "-B", "-S"]
    entry += ["-I", str(args.app.resolve())] if args.app else ["-m", "lockpaths"]
    command = [*entry, "cover", "-", "--root", "app", "--summary", "--target", "tile", "--json"]
    total = format(Decimal(1 << n), "f")
    times = []
    for run in range(args.runs + 1):
        start = perf_counter()
        payload = subprocess.check_output(command, input=fixture, cwd=ROOT, timeout=120)
        elapsed = (perf_counter() - start) * 1000
        data = json.loads(payload)
        if (data["minimum"] != n + 1 or data["plan_count"] != total
                or data["dependencies"] != 2 * n + 3 or data["direct"] != 2 * n + 3
                or data["counts"] != {"required": 1, "choice": 2 * n, "covered": 2}
                or [p["name"] for p in data["target"]["path"]] != ["app", "engine", "hub", "tile"]):
            raise RuntimeError("wrong minimum, plan count, edge classifications or shortest witness")
        if run:
            times.append(elapsed)
    print(f"Python {platform.python_version()} | {2*n+4} packages | {5*n+6} edges | 2^{n} plans")
    print(f"{args.runs} runs | median {median(times):.1f} ms  "
          f"range {min(times):.1f} .. {max(times):.1f} ms | {len(payload)} bytes")


if __name__ == "__main__":
    main()
