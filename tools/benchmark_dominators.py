"""Time a two-build removal diff where every branch swaps exactly one leaf."""

import argparse
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def chain(length: int, after: bool = False) -> bytes:
    """Each snapshot has length + 3 IDs and the same number of dependents per link."""
    direct, tail = ("red", "blue") if after else ("blue", "red")
    rows = ["version = 4"]

    def node(name, children):
        rows.extend(["", "[[package]]", f'name = "{name}"', 'version = "1.0.0"'])
        if children:
            rows.append("dependencies = " + json.dumps(children))

    node("app", ["p1", direct])
    for i in range(1, length + 1):
        node(f"p{i}", [f"p{i+1}" if i < length else tail])
    node("red", [])
    node("blue", [])
    return ("\n".join(rows) + "\n").encode("ascii")


def verify(report: dict, length: int) -> None:
    data = report["dominators"]
    changes = data["changes"]
    rows = changes["rows"]
    examples = data["examples"]
    if data["counts"]["mixed"] != length or changes["omitted"] != length - len(rows):
        raise RuntimeError("wrong number of swapped loss sets")
    for item in rows:
        size = length + 1 - int(item["package"]["name"][1:])
        if (item["before"], item["after"], item["lost_in_both"]) != (size, size, size - 1):
            raise RuntimeError("incorrect subtree overlap")
    affected = [(r["affected"]["name"], r["state"]) for r in examples["rows"]]
    if affected != [("red", "escaped"), ("blue", "newly_dependent")]:
        raise RuntimeError("incorrect swapped witnesses")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--length", type=int, default=5000)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--app", type=Path, help="run the portable application")
    parser.add_argument("--emit", choices=("before", "after"), help="write one fixture instead")
    args = parser.parse_args()
    if args.length < 1 or args.runs < 1:
        parser.error("length and runs must be positive")
    if args.emit:
        sys.stdout.buffer.write(chain(args.length, args.emit == "after"))
        return

    with tempfile.TemporaryDirectory(prefix="lockpaths-losses-") as folder:
        before, after = (Path(folder).resolve() / name for name in ("before.lock", "after.lock"))
        before.write_bytes(chain(args.length))
        after.write_bytes(chain(args.length, True))
        entry = [sys.executable, "-B", "-S"]
        entry += ["-I", str(args.app.resolve())] if args.app else ["-m", "lockpaths"]
        command = [*entry, "diff", before, after, "--root", "app", "--dominators", "--limit",
                   "2", "--trace", "p1", "--json"]
        timings = []
        for index in range(args.runs + 1):
            start = perf_counter()
            output = subprocess.check_output(command, cwd=ROOT, timeout=120)
            elapsed = (perf_counter() - start) * 1000
            verify(json.loads(output), args.length)
            if index:
                timings.append(elapsed)

    total = args.length * (args.length + 1) // 2
    print(f"Python {platform.python_version()} | {args.length + 3:,} packages per build | "
          f"{total:,} removal relationships per side")
    print(f"{args.length:,} changed loss sets | {args.runs} runs | median {median(timings):.1f} ms | "
          f"range {min(timings):.1f} .. {max(timings):.1f} ms | {len(output)} bytes")


if __name__ == "__main__":
    main()
