"""Time fresh Python processes against generated, disposable Cargo.lock snapshots."""

import argparse
from hashlib import sha256
import json
import platform
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def generate(path, count, changed=False):
    """A binary tree plus deterministic cross-edges. Every node is reachable."""
    def name(i):
        return "app" if i == 0 else f"crate-{i}"

    total = 0
    with path.open("w", encoding="utf-8") as out:
        print("version = 4", file=out)
        for i in range(count):
            children = [name(j) for j in (2 * i + 1, 2 * i + 2, 2 * i + 3) if j < count]
            version = "1.0.1" if changed and i % 103 == 1 else "1.0.0"
            print(f'\n[[package]]\nname = "{name(i)}"\nversion = "{version}"', file=out)
            if i:
                print('source = "registry+https://bench.invalid/index"', file=out)
            if children:
                print(f"dependencies = {json.dumps(children)}", file=out)
            total += len(children)
    return total


def cases(before, after, count):
    """Each workload exercises the actual CLI, with enough arguments to reproduce it."""
    last = f"crate-{count - 1}"
    selected = ("--root", "app")
    return {
        "roots": (before,),
        "stats": (before, *selected),
        "deps": (before, *selected),
        "footprint": (before, *selected, "--summary", "--target", last),
        "tree": (before, *selected),
        "why": (before, last, *selected),
        "impact": (before, last, *selected),
        "dominators": (before, *selected, "--target", last),
        "disjoint": (before, last, *selected, "--mode", "packages"),
        "simulate": (before, *selected, "--avoid", "crate-1", "--summary"),
        "graph": (before, *selected, "--target", last),
        "export": (before, *selected, "--table", "packages"),
        "workspace": (before, "--root", "crate-1", "--root", "crate-2", "--summary"),
        "workspace-diff": (before, after, "--root", "crate-1", "--root", "crate-2", "--summary"),
        "sources": (before, *selected, "--summary"),
        "duplicates": (before, *selected),
        "diff": (before, after, *selected),
        "path-diff": (before, after, *selected, "--target", last + "@1.0.0", "--kind", "retained"),
        "bundle": (before, after, *selected, "--alias-sources", "--trace", last),
        "verify": (before, after, *selected, "--alias-sources", "--trace", last),
        "graph-diff": (before, after, *selected),
        "history": (before, after, before, *selected, "--summary"),
    }


def measure(entry, command, arguments, runs, cwd):
    timings = []
    size = previous_digest = None
    if command == "verify":
        review = Path(arguments[0]).with_name("saved-review.zip")
        subprocess.run([*entry, "bundle", *arguments, "--output", review], cwd=cwd,
                       capture_output=True, check=True)
        arguments = (review,)
    for index in range(runs + 1):
        invocation = [*entry, command, *arguments, "--json"]
        if command == "bundle":
            output = Path(arguments[0]).with_name(f"review-{index:08d}.zip")
            invocation.extend(("--output", output))
        start = perf_counter()
        proc = subprocess.run(invocation, cwd=cwd, capture_output=True, check=True)
        elapsed_ms = (perf_counter() - start) * 1000
        data = json.loads(proc.stdout)
        if data["command"] != command or proc.stderr:
            raise RuntimeError(f"unexpected {command} report")
        current = len(proc.stdout)
        if command == "bundle":
            raw = output.read_bytes()
            current = len(raw)
            digest = sha256(raw).hexdigest()
            if (digest != data["sha256"] or data["bytes"] != current or
                    previous_digest is not None and digest != previous_digest):
                raise RuntimeError("review bundle changed or the receipt did not match")
            previous_digest = digest
        if size is not None and size != current:
            raise RuntimeError(f"{command} report changed between runs")
        size = current
        if index:
            timings.append(elapsed_ms)
    return {"command": command, "bytes": size, "median_ms": median(timings),
            "min_ms": min(timings), "max_ms": max(timings), "samples_ms": timings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", type=int, default=2000)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--command", choices=tuple(cases("", "", 4)), action="append",
                        help="measure only this command (repeatable, default all)")
    parser.add_argument("--app", type=Path, help="run the portable application in isolation")
    parser.add_argument("--json", action="store_true", help="include all individual timing samples")
    args = parser.parse_args()
    if args.runs < 1 or args.packages < 4:
        parser.error("expected at least one run and four packages")
    if args.app and not args.app.is_file():
        parser.error(f"missing portable application: {args.app}")
    with tempfile.TemporaryDirectory(prefix="lockpaths-benchmark-") as folder:
        before, after = ((Path(folder) / p).resolve() for p in ("before.lock", "after.lock"))
        edges = generate(before, args.packages)
        generate(after, args.packages, changed=True)
        entry = [sys.executable, "-B", "-S"]
        entry += ["-I", str(args.app.resolve())] if args.app else ["-m", "lockpaths"]
        jobs = cases(before, after, args.packages)
        report = {
            "python": platform.python_version(), "system": platform.system(),
            "machine": platform.machine(), "entry": "zipapp" if args.app else "source",
            "packages": args.packages, "edges": edges, "timed_runs": args.runs, "results": [],
        }
        if not args.json:
            print(f"Python {report['python']} | {report['system']} {report['machine']} | "
                  f"{report['entry']} | {args.packages} packages, {edges} edges | "
                  f"{args.runs} timed runs per command", flush=True)
        for cmd in dict.fromkeys(args.command or jobs):
            result = measure(entry, cmd, jobs[cmd], args.runs, folder if args.app else ROOT)
            report["results"].append(result)
            if not args.json:
                print(f"{cmd:12} median {result['median_ms']:8.1f} ms "
                      f"range {result['min_ms']:8.1f} .. {result['max_ms']:8.1f} ms "
                      f"{result['bytes']:10d} bytes", flush=True)
        if args.json:
            print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
