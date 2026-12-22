"""Measure a bounded report for many overlapping branch and name pairs."""

import argparse
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]


def fixture(branches, names, both):
    """Each branch reaches a shared hub. A second version appears after."""
    lines = ["version = 4"]

    def package(name, children=(), version="1.0.0"):
        lines.extend(["[[package]]", f'name = "{name}"', f'version = "{version}"'])
        if children:
            lines.append("dependencies = " + json.dumps(children))

    first = [f"branch-{i:06d}" for i in range(branches)]
    package("studio", first)
    for branch in first:
        package(branch, ["hub"])
    all_names = [f"asset-{i:06d}" for i in range(names)]
    selected = ["1.0.0", "2.0.0"] if both else ["1.0.0"]
    package("hub", [f"{name} {version}" for name in all_names for version in selected])
    for name in all_names:
        package(name)
        package(name, version="2.0.0")
    return ("\n".join(lines) + "\n").encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branches", type=int, default=1200)
    parser.add_argument("--names", type=int, default=1200)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--app", type=Path, help="path to a built zipapp")
    args = parser.parse_args()
    if min(args.branches, args.names, args.runs) < 1:
        parser.error("all dimensions must be positive")
    entry = [sys.executable, "-B", "-S"]
    entry += ["-I", str(args.app.resolve())] if args.app else ["-m", "lockpaths"]
    total = args.branches * args.names
    timings = []
    with TemporaryDirectory() as folder:
        old = Path(folder).resolve() / "old.lock"
        new = old.with_name("new.lock")
        old.write_bytes(fixture(args.branches, args.names, False))
        new.write_bytes(fixture(args.branches, args.names, True))
        for i in range(args.runs + 1):
            start = perf_counter()
            out = subprocess.check_output(
                [*entry, "diff", old, new, "--root", "studio", "--coexistence",
                 "--limit", "3", "--json"], cwd=ROOT, timeout=120)
            elapsed = (perf_counter() - start) * 1000
            view = json.loads(out)["coexistence"]
            changes = view["changes"]
            if (changes["total"] != total or view["multi_version"]["gained"] != total or
                    view["source_twins"]["after"] or changes["omitted"] != max(total - 3, 0) or
                    len(changes["rows"]) != min(total, 3) or
                    any(row["before"]["versions"] != ["1.0.0"] or
                        row["after"]["versions"] != ["1.0.0", "2.0.0"] for row in changes["rows"])):
                raise RuntimeError("unexpected duplicate comparison")
            if i:
                timings.append(elapsed)
    print(f"Python {platform.python_version()} | {args.branches} branches | {args.names} names | "
          f"{total:,} changed pairs | {len(changes['rows'])} rows | {args.runs} timed runs")
    print(f"median {median(timings):.1f} ms  range {min(timings):.1f} .. {max(timings):.1f} ms")


if __name__ == "__main__":
    main()
