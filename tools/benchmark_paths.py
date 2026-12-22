"""Measure route and dependency-chain queries on synthetic layered graphs."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def layered_graph(layers: int, *, cycle: bool = False) -> bytes:
    rows = ["version = 4"]

    def package(name, children):
        rows.extend(["[[package]]", f'name = "{name}"', 'version = "1.0.0"',
                     "dependencies = " + json.dumps(children)])

    package("app", ["a0", "b0"])
    for i in range(layers):
        children = [f"a{i + 1}", f"b{i + 1}"] if i + 1 < layers else ["sink"]
        for side in "ab":
            package(f"{side}{i}", children)
    package("sink", ["app"] if cycle else [])
    return ("\n".join(rows) + "\n").encode("ascii")


def changed_graph(layers: int) -> bytes:
    """Change one middle node, retaining exactly half the routes."""
    middle = layers // 2
    return layered_graph(layers).replace(f'"b{middle}"'.encode(), f'"c{middle}"'.encode())


def compare_pages(entry, fixture, layers, runs):
    per_kind = 1 << (layers - 1)
    last = format(Decimal(per_kind - 1), "f")
    print(f"2^{layers - 1} routes in each group, selecting the last route")
    with tempfile.TemporaryDirectory() as folder:
        new = Path(folder).resolve() / "after.lock"
        new.write_bytes(changed_graph(layers))
        for kind, node in (("lost", "b"), ("retained", "a"), ("gained", "c")):
            expected = ["app", *(f"b{i}" for i in range(layers)), "sink"]
            expected[layers // 2 + 1] = f"{node}{layers // 2}"
            timings = []
            for i in range(runs + 1):
                start = perf_counter()
                output = subprocess.check_output(
                    [*entry, "path-diff", "-", new, "--root", "app", "--target", "sink",
                     "--kind", kind, "--limit", "1", "--offset", last, "--json"],
                    cwd=ROOT, input=fixture, timeout=90,
                )
                elapsed = (perf_counter() - start) * 1000
                data = json.loads(output)
                groups = [data[key] for key in ("lost", "retained", "gained")]
                if (groups != [format(Decimal(per_kind), "f")] * 3
                        or data["offset"] != last or data["next_offset"] is not None
                        or len(data["paths"]) != 1
                        or [p["name"] for p in data["paths"][0]] != expected):
                    raise RuntimeError(f"unexpected {kind} page")
                if i:
                    timings.append(elapsed)
            print(f"{kind:8} last page median {median(timings):.1f} ms  "
                  f"range {min(timings):.1f} .. {max(timings):.1f} ms")


def consumer_pages(entry, fixture, layers, runs):
    """Change one middle node, comparing all shortest suffixes across sources."""
    k = layers // 2
    total = 3 * (1 << layers) - 2
    # Half the root's routes and half the routes from each earlier
    # layer use the changed node. That node loses every outgoing route.
    exclusive = 3 * (1 << (layers - 1)) - (1 << (layers - k - 1))
    kept = total - exclusive
    sizes = {"lost": exclusive, "retained": kept, "gained": exclusive}
    print(f"{2 * layers + 1} consumers on each side | final route of each set")
    with tempfile.TemporaryDirectory() as folder:
        new = Path(folder).resolve() / "after.lock"
        new.write_bytes(changed_graph(layers))
        for kind, size in sizes.items():
            # Exact package order is lexical for these simple names. The
            # final retained consumer excludes the replaced b node.
            if kind == "gained":
                first = f"c{k}"
            elif kind == "lost":
                first = max(f"b{i}" for i in range(k + 1))
            else:
                first = max((f"b{i}" for i in range(layers) if i != k), default="a0")
            start_layer = int(first[1:])
            expected = [first, *(f"b{i}" for i in range(start_layer + 1, layers)), "sink"]
            if kind == "retained" and start_layer <= k:
                expected[k - start_layer] = f"a{k}"
            last = format(Decimal(size - 1), "f")
            timings = []
            for run in range(runs + 1):
                start = perf_counter()
                output = subprocess.check_output(
                    [*entry, "path-diff", "-", new, "--target", "sink", "--root", "app",
                     "--consumers", "all", "--paths-only", "--kind", kind,
                     "--offset", last, "--limit", "1", "--json"],
                    input=fixture, cwd=ROOT, timeout=90,
                )
                elapsed = (perf_counter() - start) * 1000
                data = json.loads(output)
                if (any(data[group] != format(Decimal(count), "f") for group, count in sizes.items())
                        or data["next_offset"] is not None or data["offset"] != last
                        or data["before"]["consumer_count"] != 2 * layers + 1
                        or data["after"]["consumer_count"] != 2 * layers + 1
                        or len(data["paths"]) != 1 or [p["name"] for p in data["paths"][0]] != expected):
                    raise RuntimeError(f"unexpected {kind} consumer page")
                if run:
                    timings.append(elapsed)
            print(f"{kind:8} median {median(timings):.1f} ms  "
                  f"range {min(timings):.1f} .. {max(timings):.1f} ms")


def route_history(entry, fixture, layers, runs, *, consumers=False):
    """Interrupt paths at one middle node, then roll back four times."""
    k = layers // 2
    baseline = 1 << layers
    exclusive = baseline // 2
    options = []
    if consumers:
        baseline = 3 * baseline - 2
        exclusive = 3 * (1 << (layers - 1)) - (1 << (layers - k - 1))
        options = ["--consumers", "all", "--limit", "2"]
    retained = format(Decimal(baseline - exclusive), "f")
    restored = format(Decimal(exclusive), "f")
    expected = format(Decimal(baseline), "f")
    with tempfile.TemporaryDirectory() as folder:
        initial = Path(folder).resolve() / "original.lock"
        changed = initial.with_name("interrupted.lock")
        initial.write_bytes(fixture)
        changed.write_bytes(changed_graph(layers))
        sequence = [initial, *([changed, initial] * 4)]
        stamps = []
        for run in range(runs + 1):
            start = perf_counter()
            output = subprocess.check_output(
                [*entry, "history", *sequence, "--root", "app", "--routes", "sink", *options, "--json"],
                cwd=ROOT, timeout=120)
            elapsed = (perf_counter() - start) * 1000
            data = json.loads(output)["route_history"]
            if (not data["returned_to_baseline"] or data["changed_steps"] != 8
                    or data["continuous"] != retained or data["restored"] != restored
                    or data["net"]["retained"] != expected
                    or data["continuous_path"][layers // 2 + 1]["name"] != f"a{layers // 2}"
                    or data["restored_path"][layers // 2 + 1]["name"] != f"b{layers // 2}"
                    or any(r["lost"] != restored or r["gained"] != restored or r["retained"] != retained
                           for r in data["transitions"])):
                raise RuntimeError("unexpected continuous or restored route set")
            if consumers:
                group = data["consumers"]
                if (group["total"] != 2 * layers + 2 or group["changed"] != 2 * k + 3
                        or group["always_reaching"] != 2 * layers or group["continuous"] != 2 * layers
                        or group["restored"] != 2 * k + 2 or group["omitted"] != 2 * layers):
                    raise RuntimeError("wrong consumer route history")
            if run:
                stamps.append(elapsed)
        description = f"{2 * layers + 2} total consumers" if consumers else "half continuous and half restored"
        print(f"9 builds | {description} | median {median(stamps):.1f} ms  "
              f"range {min(stamps):.1f} .. {max(stamps):.1f} ms")


def measure_order(entry, fixture, layers, runs):
    """Check a single group's share without enumerating any of the chains."""
    total = 1 << layers
    samples = []
    for i in range(runs + 1):
        start = perf_counter()
        payload = subprocess.check_output(
            [*entry, "order", "-", "--root", "app", "--target", "a0", "--summary", "--json"],
            cwd=ROOT, input=fixture, timeout=90)
        elapsed = (perf_counter() - start) * 1000
        data = json.loads(payload)
        if (data["longest_count"] != format(Decimal(total), "f")
                or data["focus"]["longest_through"] != format(Decimal(total // 2), "f")
                or data["layer_count"] != layers + 2
                or data["mandatory_group_count"] != 2
                or data["critical_group_count"] != 2 * layers + 2):
            raise RuntimeError("incorrect dependency order or participation counts")
        if i:
            samples.append(elapsed)
    print(f"order summary median {median(samples):.1f} ms  "
          f"range {min(samples):.1f} .. {max(samples):.1f} ms | {len(payload)} bytes")


def measure_order_pages(entry, fixture, layers, runs):
    """Seek the last chain in each selection and verify every member in sequence."""
    for target in (None, f"a{layers // 2}"):
        total = 1 << (layers - int(target is not None))
        offset = format(Decimal(total - 1), "f")
        options = ["--target", target] if target else []
        expected = ["sink", *(target if target == f"a{i}" else f"b{i}"
                             for i in reversed(range(layers))), "app"]
        samples = []
        for i in range(runs + 1):
            start = perf_counter()
            payload = subprocess.check_output(
                [*entry, "order", "-", "--root", "app", "--chains", *options,
                 "--offset", offset, "--limit", "1", "--json"],
                cwd=ROOT, input=fixture, timeout=90)
            elapsed = (perf_counter() - start) * 1000
            data = json.loads(payload)
            names = {g["group_id"]: g["members"][0]["name"] for g in data["chain_groups"]}
            if (data["chain_count"] != format(Decimal(total), "f") or data["offset"] != offset
                    or data["next_offset"] is not None or data["chain_length"] != layers + 2
                    or len(data["chains"]) != 1 or len(names) != layers + 2
                    or [names[g] for g in data["chains"][0]] != expected):
                raise RuntimeError("incorrect final dependency chain")
            if i:
                samples.append(elapsed)
        print(f"order last page {target or 'all'} median {median(samples):.1f} ms  "
              f"range {min(samples):.1f} .. {max(samples):.1f} ms | {len(payload)} bytes")


def measure_order_diagram(entry, fixture, layers, runs):
    target = f"a{layers // 2}"
    paths = 1 << (layers - 1)
    samples = []
    for i in range(runs + 1):
        start = perf_counter()
        payload = subprocess.check_output(
            [*entry, "order", "-", "--root", "app", "--target", target,
             "--diagram", "--hide-context", "--json"],
            cwd=ROOT, input=fixture, timeout=90)
        elapsed = (perf_counter() - start) * 1000
        data = json.loads(payload)
        edge_count = 4 * layers - (2 if layers == 1 else 3 if layers == 2 else 4)
        # A middle target removes two incoming and two outgoing choices.
        # At a boundary it had only one link on that side.
        mandatory = {n["members"][0]["name"] for n in data["nodes"] if n["every_chain"]}
        if (data["chain_count"] != format(Decimal(paths), "f") or len(data["nodes"]) != 2*layers+1
                or len(data["edges"]) != edge_count or mandatory != {"app", target, "sink"}
                or any(not link["selected"] for link in data["edges"])):
            raise RuntimeError("incorrect group or edge participation in chain diagram")
        if i:
            samples.append(elapsed)
    print(f"order diagram {target} median {median(samples):.1f} ms  "
          f"range {min(samples):.1f} .. {max(samples):.1f} ms | {len(payload)} bytes")


def measure_order_diff(entry, fixture, layers, runs):
    """The replacement at a single middle layer affects half the chains."""
    half = format(Decimal(1 << (layers - 1)), "f")
    total = format(Decimal(1 << layers), "f")
    times = []
    with tempfile.TemporaryDirectory() as folder:
        changed = Path(folder).resolve() / "after.lock"
        changed.write_bytes(changed_graph(layers))
        for step in range(runs + 1):
            start = perf_counter()
            payload = subprocess.check_output(
                [*entry, "diff", "-", changed, "--root", "app", "--order", "--limit", "1", "--json"],
                cwd=ROOT, input=fixture, timeout=90)
            elapsed = (perf_counter() - start) * 1000
            data = json.loads(payload)["order"]
            if (any(data[key] != half for key in ("lost", "retained", "gained"))
                    or data["before"]["longest_count"] != total
                    or data["after"]["longest_count"] != total
                    or data["changes"]["omitted"] != 1 or data["changes"]["total"] != 2
                    or data["states"]["unchanged"] != 2*layers+1):
                raise RuntimeError("incorrect exact longest chain turnover")
            if step:
                times.append(elapsed)
    print(f"order diff median {median(times):.1f} ms  "
          f"range {min(times):.1f} .. {max(times):.1f} ms | {len(payload)} bytes")


def measure_order_history(entry, fixture, layers, runs):
    """An alternating nine-build sequence restores exactly half the baseline chains."""
    half = 1 << (layers - 1)
    times = []
    with tempfile.TemporaryDirectory() as folder:
        old, new = (Path(folder).resolve() / f"{stem}.lock" for stem in ("old", "new"))
        old.write_bytes(fixture)
        new.write_bytes(changed_graph(layers))
        files = [old, new] * 4 + [old]
        for i in range(runs + 1):
            start = perf_counter()
            payload = subprocess.check_output(
                [*entry, "history", *files, "--root", "app", "--order", "--summary", "--json"],
                cwd=ROOT, timeout=90)
            elapsed = (perf_counter() - start) * 1000
            data = json.loads(payload)["order_history"]
            if (data["continuous"] != format(Decimal(half), "f")
                    or data["restored"] != format(Decimal(half), "f")
                    or data["totals"]["lost"] != format(Decimal(8*half), "f")
                    or data["totals"]["gained"] != format(Decimal(8*half), "f")
                    or data["events"]["total"] != 8*(2*layers+2)
                    or data["changed_steps"] != 8 or not data["returned_to_baseline"]):
                raise RuntimeError("incorrect longest chain history")
            if i:
                times.append(elapsed)
    print(f"order history 9 builds median {median(times):.1f} ms  "
          f"range {min(times):.1f} .. {max(times):.1f} ms | {len(payload)} bytes")


def measure_chain_pages(entry, fixture, layers, runs, *, explain=False):
    """Check exact last witnesses in all three longest-chain sets."""
    half = 1 << (layers - 1)
    size = format(Decimal(half), "f")
    offset = format(Decimal(half - 1), "f")
    with tempfile.TemporaryDirectory() as folder:
        changed = Path(folder).resolve() / "other.lock"
        changed.write_bytes(changed_graph(layers))
        for kind, choice in (("lost", "b"), ("retained", "a"), ("gained", "c")):
            expected = ["sink", *(f"b{i}" for i in reversed(range(layers))), "app"]
            expected[layers - layers//2] = f"{choice}{layers//2}"
            timings = []
            for i in range(runs + 1):
                start = perf_counter()
                output = subprocess.check_output(
                    [*entry, "chain-diff", "-", changed, "--root", "app", "--kind", kind,
                     "--limit", "1", "--offset", offset, "--json", *(["--explain"] if explain else [])],
                    cwd=ROOT, input=fixture, timeout=90)
                elapsed = (perf_counter() - start) * 1000
                data = json.loads(output)
                if explain:
                    detail, = data["explanations"]
                    expected_state = "retained" if kind == "retained" else "groups_changed"
                    missing = [] if kind == "retained" else [data["chains"][0][layers - layers//2]]
                    if (detail["state"] != expected_state or detail["unmatched_groups"] != missing
                            or detail["missing_links"]):
                        raise RuntimeError(f"incorrect explanation for {kind} chain")
                names = {g["group_id"]: g["members"][0]["name"] for g in data["chain_groups"]}
                if (any(data[k] != size for k in ("lost", "retained", "gained", "chain_count"))
                        or data["next_offset"] is not None or data["offset"] != offset
                        or len(data["chains"]) != 1 or len(names) != layers + 2
                        or [names[g] for g in data["chains"][0]] != expected):
                    raise RuntimeError(f"incorrect last {kind} chain")
                if i:
                    timings.append(elapsed)
            print(f"chain-diff {kind} median {median(timings):.1f} ms  "
                  f"range {min(timings):.1f} .. {max(timings):.1f} ms | {len(output)} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layers", type=int, default=256)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--app", type=Path, help="run the portable application")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--emit", action="store_true", help="print the fixture instead of timing it")
    action.add_argument("--consumer-history", action="store_true",
                        help="time nine builds across all consumers")
    action.add_argument("--history", action="store_true", help="time nine builds with a rollback")
    action.add_argument("--consumer-diff", action="store_true",
                        help="time lost, retained and gained paths across all consumers")
    action.add_argument("--explain", action="store_true", help="seek and explain changed longest chains")
    action.add_argument("--chain-diff", action="store_true", help="seek lost, retained and gained chains")
    action.add_argument("--order-history", action="store_true", help="time longest chain rollbacks")
    action.add_argument("--order-diff", action="store_true", help="time changed longest chains")
    action.add_argument("--order-diagram", action="store_true", help="time selected chain diagrams")
    action.add_argument("--order-pages", action="store_true", help="seek the last longest chains")
    action.add_argument("--order", action="store_true", help="time exact longest-chain counts")
    action.add_argument("--cycle", action="store_true", help="time shortest cycles through the application")
    action.add_argument("--impact", action="store_true", help="time routes from every consumer")
    action.add_argument("--compare", action="store_true", help="time lost, retained and gained pages")
    args = parser.parse_args()
    if min(args.layers, args.runs) < 1:
        parser.error("layers and runs must be positive")
    fixture = layered_graph(args.layers, cycle=args.cycle)
    if args.emit:
        sys.stdout.buffer.write(fixture)
        return
    entry = [sys.executable, "-B", "-S"]
    entry += ["-I", str(args.app.resolve())] if args.app else ["-m", "lockpaths"]
    total = 1 << args.layers
    if args.impact or args.consumer_diff or args.consumer_history:
        total = 3 * total - 2
    description = (f"3 * 2^{args.layers} - 2 consumer" if args.impact or args.consumer_diff or args.consumer_history
                   else f"2^{args.layers}")
    measure = "timed runs" if any((args.history, args.consumer_history, args.order,
                                   args.order_diagram, args.order_diff, args.order_history)) else "timed runs per page"
    print(f"Python {platform.python_version()} | {2 * args.layers + 2} packages | "
          f"{4 * args.layers + int(args.cycle)} edges | {description} routes | {args.runs} {measure}")
    if args.chain_diff or args.explain:
        return measure_chain_pages(entry, fixture, args.layers, args.runs, explain=args.explain)
    if args.order_history:
        return measure_order_history(entry, fixture, args.layers, args.runs)
    if args.order_diff:
        return measure_order_diff(entry, fixture, args.layers, args.runs)
    if args.order_diagram:
        return measure_order_diagram(entry, fixture, args.layers, args.runs)
    if args.order_pages:
        return measure_order_pages(entry, fixture, args.layers, args.runs)
    if args.order:
        return measure_order(entry, fixture, args.layers, args.runs)
    if args.history or args.consumer_history:
        route_history(entry, fixture, args.layers, args.runs, consumers=args.consumer_history)
        return
    if args.consumer_diff:
        consumer_pages(entry, fixture, args.layers, args.runs)
        return
    if args.compare:
        compare_pages(entry, fixture, args.layers, args.runs)
        return
    for label, number, side in (("first", 0, "a"), ("last", total - 1, "b")):
        offset = format(Decimal(number), "f")
        expected = ["app", *(f"{side}{i}" for i in range(args.layers)), "sink"]
        selection = ["why", "-", "sink", "--root", "app"]
        if args.cycle:
            selection = ["cycle", "-", "app", "--mandatory"]
            expected.append("app")
        if args.impact:
            selection = ["impact", "-", "sink", "--routes", "all", "--paths-only"]
            if not number:
                expected = [f"a{args.layers - 1}", "sink"]
        timings = []
        for i in range(args.runs + 1):
            start = perf_counter()
            output = subprocess.check_output(
                [*entry, *selection, "--limit", "1",
                 "--offset", offset, "--json"], cwd=ROOT, input=fixture, timeout=60,
            )
            elapsed = (perf_counter() - start) * 1000
            data = json.loads(output)
            if args.cycle:
                mandatory = data["mandatory"]
                if ([p["name"] for p in mandatory["packages"]] != ["sink"] or
                        [(e["from"]["name"], e["to"]["name"]) for e in mandatory["edges"]] != [("sink", "app")]):
                    raise RuntimeError("wrong mandatory return link")
            page = data["route_page"] if args.impact else data
            if (page["shortest_count"] != format(Decimal(total), "f")
                    or page["offset"] != offset or len(data["paths"]) != 1
                    or [p["name"] for p in data["paths"][0]] != expected):
                raise RuntimeError(f"unexpected {label} path")
            if i:
                timings.append(elapsed)
        print(f"{label:5} page  median {median(timings):.1f} ms  "
              f"range {min(timings):.1f} .. {max(timings):.1f} ms")


if __name__ == "__main__":
    main()
