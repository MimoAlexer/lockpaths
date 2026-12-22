"""Measure repeated link changes with a stable set of package IDs."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def graph(count, linked, cyclic=False):
    """The application always reaches every ID. Only the links to shared vary."""
    def entry(name, deps):
        return (f'[[package]]\nname = "{name}"\nversion = "1.0.0"\n'
                f'dependencies = {json.dumps(deps)}\n\n')
    branches = [f"branch-{index:06d}" for index in range(count)]
    text = "version = 4\n\n" + entry("app", ["shared", *branches]) + entry("shared", branches if cyclic else [])
    return (text + "".join(entry(name, ["shared"] if linked else []) for name in branches)).encode()


def measure_saved(entry, sequence, branches, runs):
    """Prepare a single file outside the timed region and launch a fresh CLI each time."""
    database = sequence[0].with_name("saved.sqlite")
    receipt = json.loads(subprocess.check_output(
        [*entry, "history", *sequence, "--root", "app", "--database", database, "--json"],
        cwd=ROOT, timeout=180))
    if not receipt["returned_to_baseline"]:
        raise RuntimeError("expected rollback")
    last = str(len(sequence))
    projected = sequence[0].with_name("selected.sqlite")
    subprocess.check_output([*entry, "history", database, "--from-history",
                             "--build", last, "--build", "2", "--build", "1", "--build", last,
                             "--database", projected, "--json"], cwd=ROOT, timeout=180)
    jobs = {
        "verify": ["verify", database, "--history"],
        "stats": ["stats", database, "--build", last],
        "changed pair": ["diff", database, "--from-history", "1", "2", "--summary"],
        "endpoints": ["diff", database, "--from-history", "1", last, "--summary"],
        "check source": ["verify", projected, "--history", "--against", database],
    }
    print(f"Python {platform.python_version()} | {last} saved builds | {branches+2} packages | "
          f"{receipt['bytes']} bytes | {runs} timed runs")
    for label, args in jobs.items():
        samples = []
        for run in range(runs + 1):
            start = perf_counter()
            output = subprocess.check_output([*entry, *args, "--json"], cwd=ROOT, timeout=180)
            elapsed = (perf_counter() - start) * 1000
            data = json.loads(output)
            if label == "verify":
                ok = (data["consistent"] and data["returned_to_baseline"] and
                      data["changed_transitions"] == len(sequence) - 1 and data["rows"] == receipt["rows"])
            elif label == "check source":
                ok = (data["consistent"] and data["verified_generations"] == 1 and
                      data["source_checks"][0]["builds_checked"] == 4 and
                      data["source_checks"][0]["sha256"] == receipt["sha256"])
            elif label == "stats":
                ok = data["edge_count"] == 2 * branches + 1 and data["package_count"] == branches + 2
            elif label == "changed pair":
                ok = data["changed"] and data["counts"]["edges_removed"] == branches
            else:
                ok = not data["changed"] and data["after_build"] == len(sequence)
            if not ok:
                raise RuntimeError(f"wrong {label} result")
            if run:
                samples.append(elapsed)
        print(f"{label:13} median {median(samples):.1f} ms  "
              f"range {min(samples):.1f} .. {max(samples):.1f} ms")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branches", type=int, default=1000)
    parser.add_argument("--cycles", type=int, default=8, help="number of remove and restore pairs")
    parser.add_argument("--runs", type=int, default=3)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cycle-history", action="store_true", help="time cyclic intervals and changes")
    mode.add_argument("--events", action="store_true", help="time the first three change events")
    mode.add_argument("--saved", action="store_true", help="time verification and graph replay")
    mode.add_argument("--database", action="store_true", help="time SQLite export and event queries")
    parser.add_argument("--app", type=Path, help="path to a built zipapp")
    args = parser.parse_args()
    if min(args.branches, args.cycles, args.runs) < 1:
        parser.error("all dimensions must be positive")
    entry = [sys.executable, "-B", "-S"]
    entry += ["-I", str(args.app.resolve())] if args.app else ["-m", "lockpaths"]
    snapshots = 2 * args.cycles + 1
    events = args.branches * args.cycles
    timings, queries = [], []
    with TemporaryDirectory() as folder:
        first = Path(folder).resolve() / "linked.lock"
        middle = first.with_name("unlinked.lock")
        first.write_bytes(graph(args.branches, True, args.cycle_history))
        middle.write_bytes(graph(args.branches, False, args.cycle_history))
        sequence = [first, *([middle, first] * args.cycles)]
        if args.saved:
            return measure_saved(entry, sequence, args.branches, args.runs)
        if args.cycle_history:
            view = "--cycles"
        else:
            view = "--database" if args.database else "--events" if args.events else "--lifetimes"
        for run in range(args.runs + 1):
            destination = first.with_name(f"history-{run}.sqlite")
            options = [view, str(destination)] if args.database else [view, "--limit", "3"]
            start = perf_counter()
            out = subprocess.check_output(
                [*entry, "history", *sequence, "--root", "app", *options, "--json"],
                cwd=ROOT, timeout=180)
            elapsed = (perf_counter() - start) * 1000
            history = json.loads(out)
            if not history["returned_to_baseline"]:
                raise RuntimeError("rollback missing")
            if args.database:
                import sqlite3

                expected = {"snapshots": snapshots, "packages": args.branches + 2,
                            "memberships": args.branches + 2, "edges": events + 2 * args.branches + 1}
                if history["rows"] != expected:
                    raise RuntimeError("wrong interval count")
                with closing(sqlite3.connect(destination.as_uri() + "?mode=ro", uri=True)) as db:
                    start = perf_counter()
                    counts = dict(db.execute("SELECT kind, count(*) FROM change_events GROUP BY kind"))
                    query_elapsed = (perf_counter() - start) * 1000
                    if counts != {"edges_added": events, "edges_removed": events}:
                        raise RuntimeError("wrong event counts in database")
                if run:
                    queries.append(query_elapsed)
            elif args.cycle_history:
                data = history["cycle_history"]
                counts = data["totals"]["edges"]
                links = data["lifetimes"]["edges"]
                spans = [{"first": i, "last": i} for i in range(1, snapshots + 1, 2)]
                if (not data["returned_to_baseline"] or data["changed_steps"] != snapshots - 1 or
                        counts["became_cyclic"] != events or counts["ceased_cyclic"] != events or
                        counts["removed"] != events or counts["added"] != events or
                        links["counts"]["interrupted"] != 2 * args.branches or
                        links["rows"][0]["spans"] != spans or
                        data["totals"]["states"]["formed"] != args.cycles or
                        data["totals"]["states"]["dissolved"] != args.cycles):
                    raise RuntimeError("wrong cycle changes or spans")
            elif args.events:
                log = history["events"]
                if (log["total"] != events * 2 or log["counts"]["edges_added"] != events or
                        log["counts"]["edges_removed"] != events or
                        log["omitted"] != max(0, events * 2 - 3) or
                        log["rows"][0]["kind"] != "edges_removed" or
                        log["rows"][0]["change"]["to"]["name"] != "shared"):
                    raise RuntimeError("wrong change log")
            else:
                links = history["lifetimes"]["edges"]
                ids = history["lifetimes"]["packages"]
                spans = [{"first": i, "last": i} for i in range(1, snapshots + 1, 2)]
                if (ids["counts"]["persistent"] != args.branches + 2 or
                        links["additions"] != events or links["removals"] != events or
                        links["counts"]["interrupted"] != args.branches or links["rows"][0]["spans"] != spans or
                        links["reintroduced"] != args.branches or links["total"] != 2 * args.branches + 1):
                    raise RuntimeError("wrong link or package lifetime")
            if run:
                timings.append(elapsed)
    print(f"Python {platform.python_version()} | {view} | {snapshots} builds | {args.branches+2} packages | "
          f"{events} links removed and restored | {args.runs} timed runs")
    print(f"median {median(timings):.1f} ms  range {min(timings):.1f} .. {max(timings):.1f} ms")
    if queries:
        print(f"change_events grouping median {median(queries):.1f} ms  "
              f"range {min(queries):.1f} .. {max(queries):.1f} ms | {history['bytes']} bytes")


if __name__ == "__main__":
    main()
