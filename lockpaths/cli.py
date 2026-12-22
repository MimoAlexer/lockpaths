"""Command-line input and output for Lockpaths."""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Collection, Iterator, Sequence

from . import __version__, reports
from .comparison import Comparison
from .consumer_diff import consumer_diff
from .consumer_routes import ORIGINS
from .delta import diff_dot, graph_diff
from .diagram import diagram, dot
from .disjoint import MODES, disjoint
from .dominators import dominators
from .first_hop import select_via
from .footprint import footprint
from .graph import distances
from .history import history
from .history_tables import HISTORY_COLUMNS, HistoryTable
from .model import SQLITE_HEADER, InputError, Lockfile, OptionError, OutputError, Package
from .path_diff import KINDS as PATH_KINDS, path_diff
from .render import text_lines
from .samples import SAMPLES, demo, read_sample
from .simulation import simulate
from .sources import alias_sources, sources
from .stats import stats
from .table_diff import ComparisonTable
from .tables import COLUMNS, ExportTable, Table
from .tree import tree
from .workspace import workspace
from .workspace_diff import resolve_pairs, workspace_diff


STDIN = Path("-")


class SingleSelector(argparse.Action):
    """Repeated selectors on single-valued options can hide a caller mistake."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            raise argparse.ArgumentError(self, "can be supplied only once")
        setattr(namespace, self.dest, values)


class WorkspaceSelection(argparse.Action):
    """Keep comparisons in the order in which their flags were given."""

    def __call__(self, parser, namespace, values, option_string=None):
        if option_string == "--pair":
            entry = tuple(values)
        elif option_string == "--added-root":
            entry = (None, values)
        elif option_string == "--removed-root":
            entry = (values, None)
        else:
            entry = (values, values)
        previous = getattr(namespace, self.dest, None)
        if previous is None:
            previous = []
            setattr(namespace, self.dest, previous)
        previous.append(entry)


def _load(path: Path) -> Lockfile:
    if path != STDIN:
        return Lockfile.load(path)
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise InputError("<stdin>: standard input unavailable")
    try:
        data = stream.read()
    except (OSError, ValueError) as exc:
        raise InputError(f"<stdin>: {exc}") from exc
    if data is None:
        raise InputError("<stdin>: no data available")
    return Lockfile.from_bytes(data, "<stdin>")


def _bundle_input(path: Path):
    from io import BytesIO
    from .replay import read_bundle

    if path != STDIN:
        try:
            with path.open("rb") as stream:
                if stream.peek(len(SQLITE_HEADER)).startswith(SQLITE_HEADER):
                    raise OptionError("expected a review ZIP. For SQLite use verify --history, "
                                      "--build N or --from-history A B")
                return read_bundle(stream)
        except OSError as exc:
            raise InputError("invalid or unreadable Lockpaths review bundle") from exc
    try:
        raw = sys.stdin.buffer.read()
    except (AttributeError, ValueError, OSError) as exc:
        raise InputError("cannot read review ZIP from standard input") from exc
    return read_bundle(BytesIO(raw))


def _comparison_input(path: Path, selector: str | None, side: str) -> tuple[Lockfile, Package | None]:
    graph = _load(path)
    return graph, _comparison_root(graph, selector, side, path)


def _comparison_root(graph: Lockfile, selector: str | None, side: str, path: Path) -> Package | None:
    try:
        return graph.select(selector) if selector is not None else None
    except InputError as exc:
        label = "<stdin>" if path == STDIN else str(path)
        raise InputError(f"{side} ({label}): {exc}") from exc


def _path_targets(delta: Comparison, args: argparse.Namespace) -> tuple[Package, Package | None]:
    """Resolve a common ID against the union or two explicitly aligned endpoints."""
    before, after = delta.before, delta.after
    left, right = before.packages, after.packages
    if not args.consumers:
        left, right = left - {before.root}, right - {after.root}
    if args.after_target is None:
        return before.graph.select(args.target, left | right, also=after.graph), None

    def select(graph, scope, selector, side):
        try:
            return graph.select(selector, scope, require_scope=True)
        except InputError as exc:
            raise InputError(f"{side} target: {exc}") from exc

    return (select(before.graph, left, args.target, "before"),
            select(after.graph, right, args.after_target, "after"))


def output_file(value: str) -> Path:
    """Reject stream markers and directory spellings before normalizing paths."""
    if value == "-" or os.path.basename(value) in ("", ".", ".."):
        raise argparse.ArgumentTypeError("expected a new filename, not a directory or standard output")
    return Path(value)


def build_index(value: str) -> int:
    digits = value.lstrip("0")
    if (not value.isascii() or not value.isdecimal() or not digits or
            len(digits) > 19 or int(digits) > (1 << 63) - 1):
        raise argparse.ArgumentTypeError("expected a positive build index")
    return int(digits)


def layer_number(value: str) -> int:
    try:
        return build_index(value)
    except argparse.ArgumentTypeError as exc:
        raise argparse.ArgumentTypeError("expected a positive layer number") from exc


def page_offset(value: str) -> int:
    if not value.isascii() or not value.isdecimal():
        raise argparse.ArgumentTypeError("expected a nonnegative decimal integer")
    return int(Decimal(value))


def positive_limit(value: str) -> int:
    message = "expected an integer from 1 to 1000"
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(message) from exc
    if not 1 <= number <= 1000:
        raise argparse.ArgumentTypeError(message)
    return number


def display_bound(value: str, minimum: int) -> int | None:
    if value == "all":
        return None
    message = f"expected 'all' or an integer of at least {minimum}"
    try:
        bound = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(message) from exc
    if bound < minimum:
        raise argparse.ArgumentTypeError(message)
    return bound


def _pair_token(value: str) -> str:
    # Some argparse releases accept option tokens as values of nargs=2.
    # Never let a missing selector consume --alias-sources or another flag.
    if value == "-h" or value.startswith("--"):
        raise argparse.ArgumentTypeError("expected two values before the next option")
    return value


def _selections(args: argparse.Namespace, key: str, size: int) -> dict[int, str]:
    choices = {}
    for raw, selector in getattr(args, key + "_at"):
        try:
            index = int(raw) if raw.isascii() and raw.isdecimal() else 0
        except ValueError:
            index = 0
        if not 1 <= index <= size:
            raise InputError(f"--{key}-at expects a build index from 1 to {size}")
        if index in choices:
            raise InputError(f"--{key}-at supplied more than once for snapshot {index}")
        choices[index] = selector
    if (key == "root" and choices and args.root is None and len(choices) != size
            and not args.from_history):
        missing = next(i for i in range(1, size + 1) if i not in choices)
        raise InputError(f"snapshot {missing} needs a selector. Supply --root or --root-at for every snapshot")
    return choices


def _history_analysis(args, table, graphs, size):
    return history(graphs, args.root, summary=args.summary, trace=args.trace,
                   lifetimes=args.lifetimes, names=args.name, limit=getattr(args, "limit", 20),
                   root_at=_selections(args, "root", size), events=args.events, table=table,
                   routes=args.routes, target_at=_selections(args, "target", size),
                   consumers=args.consumers, cycles=args.cycles, order=args.order)


def _history_replay(args, table):
    from .history_reader import merge_keys, open_history, ordered_keys

    with open_history(args.files[0]) as reader:
        order = args.build or list(range(1, reader.size + 1))
        if len(order) < 2:
            raise OptionError("select at least two --build positions or omit --build for all builds")
        if max(order) > reader.size:
            raise OptionError(f"select history builds from 1 to {reader.size}")
        keys, names, roots = {}, [], []

        def graphs():
            for saved in reader.builds(order):
                if roots and (roots[0] is None) != (saved.root is None):
                    raise InputError("inconsistent stored root selections")
                merge_keys(keys, saved.package_ids)
                names.append(saved.row["file"])
                roots.append(saved.root.record() if saved.root else None)
                yield saved.graph

        result = _history_analysis(args, table, graphs(), len(order))
        ids = ordered_keys(keys)
        metadata = {**reader.metadata(), "from_history": True, "source_builds": order,
                    "stored_roots": roots, "capture_relative": roots[0] is not None}
        if isinstance(result, HistoryTable):
            rows = result.snapshots
            result.bind_history(ids, metadata)
            if args.database:
                from .history_lineage import project_lineage

                result.lineage = project_lineage(reader, args.files[0], order)
        else:
            rows = result["snapshots"]
            result.update(metadata)
        for row, name in zip(rows, names, strict=True):
            row["file"] = name
        return result, ids.keys()


def _pair_arguments(cmd: argparse.ArgumentParser, *, allow_saved: bool = True) -> None:
    if allow_saved:
        cmd.add_argument("before", type=Path, help="baseline Cargo.lock, review ZIP with --from-bundle "
                         "or SQLite history with --from-history")
        cmd.add_argument("after", type=Path, nargs="?", help="comparison Cargo.lock (omit for saved pairs)")
    else:
        cmd.add_argument("before", type=Path, help="baseline Cargo.lock")
        cmd.add_argument("after", type=Path, help="comparison Cargo.lock")


def parser(*, history_only: bool = False, selected: str | None = None) -> argparse.ArgumentParser:
    """Build one known command on demand, or all commands for help and diagnostics."""
    main = argparse.ArgumentParser(
        prog="lockpaths", allow_abbrev=False,
        description="Inspect resolved Cargo.lock graphs entirely offline.",
        epilog=("Select by NAME, NAME@VERSION, or NAME@VERSION::SOURCE. "
                "Use - for one input on standard input."),
    )
    main.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = main.add_subparsers(dest="command", required=True, metavar="COMMAND")
    descriptions = {
        "demo": "Try the bundled reports or print a synthetic lockfile.",
        "stats": "Summarize components, cycles, graph depth and direct link counts.",
        "order": "Group cycles and show dependency-first layers and longest chains.",
        "roots": "List local packages and the inferred root.",
        "deps": "Separate direct and transitive dependencies of one root.",
        "dominators": "Rank the effects of single package or link removals.",
        "cover": "Find minimum sets of direct links preserving package reachability.",
        "footprint": "Measure shared and exclusive dependencies for each direct edge.",
        "tree": "Show a dependency tree or reverse consumer tree.",
        "cycle": "Find shortest cycles through a package and links shared by every return route.",
        "why": "Find reverse dependents and shortest paths to a package.",
        "disjoint": "Find maximum disjoint routes and a minimum separating cut.",
        "impact": "List direct and transitive consumers across a lockfile.",
        "simulate": "Measure removals in memory without changing the lockfile.",
        "graph": "Export dependency edges as Graphviz DOT or JSON.",
        "export": "Write joinable package or edge rows as UTF-8 CSV or JSON.",
        "workspace": "Compare dependency sets for two or more selected roots.",
        "workspace-diff": "Compare selected applications across two builds.",
        "sources": "Count packages and incoming and outgoing links by source.",
        "duplicates": "Group names with multiple versions or sources.",
        "history": "Compare an ordered sequence, including temporary dependencies.",
        "verify": "Check the consistency of a review ZIP or a saved SQLite history.",
        "bundle": "Create a new ZIP with a review, diff, joined tables, graph and manifest.",
        "diff": "Compare two snapshots, including dependency edges.",
        "graph-diff": "Draw changed packages and dependency edges as DOT or JSON.",
        "path-diff": "Page through lost, retained or gained shortest routes to one dependency.",
        "chain-diff": "Page through lost, retained or gained longest dependency chains.",
    }
    if history_only:
        selected = "history"
    if selected in descriptions:
        descriptions = {selected: descriptions[selected]}
    for name, description in descriptions.items():
        cmd = commands.add_parser(name, help=description, description=description,
                                  allow_abbrev=False,
                                  epilog=(None if name == "demo" else
                                          "Use - for a review ZIP on standard input." if name == "verify" else
                                          "Use - to read one lockfile from standard input. SQLite histories "
                                          "need a named file." if name == "history" else
                                          "Use - to read one input from standard input."))
        if name == "demo":
            action = cmd.add_mutually_exclusive_group()
            action.add_argument("--list", dest="list_samples", action="store_true",
                                help="list the bundled synthetic lockfiles")
            action.add_argument("--emit", choices=tuple(SAMPLES), metavar="NAME",
                                help="write the named lockfile to stdout (see --list)")
        elif name == "verify":
            cmd.add_argument("file", type=Path, help="review ZIP or a SQLite file with --history")
            cmd.add_argument("--history", action="store_true",
                             help="check every saved build, transition and interval in a SQLite history")
            cmd.add_argument("--against", action="append", type=Path, default=[], metavar="SOURCE",
                             help="check selected builds against a parent SQLite file. Repeat for earlier "
                                  "generations, starting with the immediate source (requires --history)")
            cmd.add_argument("--list-builds", action="store_true",
                             help="include build numbers, files, roots, counts, source history mappings "
                                  "and digests (requires --history)")
        elif name == "history":
            cmd.add_argument("files", nargs="+", type=Path, metavar="FILE",
                             help="two or more lockfiles, or one SQLite file with --from-history")
            cmd.add_argument("--from-history", action="store_true",
                             help="replay a named SQLite history in stored order unless --build is used. "
                                  "Add --database to save a new file with source positions")
            cmd.add_argument("--build", action="append", type=build_index, default=[], metavar="N",
                             help="append a saved build to the selected sequence. Repeat in the desired "
                                  "order. --root-at and --target-at count positions in this sequence")
            cmd.add_argument("--root-at", action="append", default=[], nargs=2, type=_pair_token,
                             metavar=("INDEX", "SELECTOR"),
                             help="override --root for one build by one-based index (repeatable)")
            cmd.add_argument("--consumers", action=SingleSelector, choices=ORIGINS,
                             help="track shortest paths from these consumers (requires --routes)")
            cmd.add_argument("--target-at", action="append", default=[], nargs=2, type=_pair_token,
                             metavar=("INDEX", "SELECTOR"),
                             help="override --routes for one build by one-based index (repeatable)")
            analysis = cmd.add_mutually_exclusive_group()
            analysis.add_argument("--routes", action=SingleSelector, metavar="TARGET",
                                  help="count continuous and restored shortest routes to one dependency")
            analysis.add_argument("--order", action="store_true",
                                  help="track dependency positions, continuous and restored longest chains")
            analysis.add_argument("--cycles", action="store_true",
                                  help="compare cyclic groups and track intervals of cyclic membership")
            analysis.add_argument("--lifetimes", action="store_true",
                                  help="show intervals of package and link presence")
            analysis.add_argument("--events", action="store_true",
                                  help="list exact changes by build step, including rollbacks")
            analysis.add_argument("--table", choices=tuple(HISTORY_COLUMNS), action=SingleSelector,
                                  help="export a complete joinable history table (default format CSV)")
            analysis.add_argument("--database", type=output_file, action=SingleSelector, metavar="FILE",
                                  help="write all four tables and query views to a new SQLite database")
            cmd.add_argument("--name", action="append", default=[], metavar="NAME",
                             help="filter --events, --lifetimes, --cycles or --order rows by name (repeatable)")
            display = cmd.add_mutually_exclusive_group()
            display.add_argument("--summary", action="store_true",
                                 help="omit package and link lists, preserving totals")
            display.add_argument("--limit", type=lambda s: display_bound(s, 1),
                                 default=argparse.SUPPRESS, metavar="N",
                                 help="rows in --events, --consumers, --order, --cycles or --lifetimes (default 20, or all)")
            cmd.add_argument("--trace", action="append", default=[], metavar="NAME",
                             help="trace the named package across every snapshot")
            status = cmd.add_mutually_exclusive_group()
            status.add_argument("--exit-code", action="store_true",
                                help="return 1 if any adjacent snapshots differ")
            status.add_argument("--order-exit-code", action="store_true",
                                help="return 1 for position or longest chain changes across steps (requires --order)")
            status.add_argument("--cycle-exit-code", action="store_true",
                                help="return 1 for any change to cyclic links across steps (requires --cycles)")
            status.add_argument("--route-exit-code", action="store_true",
                                help="return 1 only for a change to shortest paths (requires --routes)")
        elif name == "workspace-diff":
            _pair_arguments(cmd)
            cmd.add_argument("--root", action=WorkspaceSelection, dest="pairs", metavar="SELECTOR",
                             help="select the same root on both sides (use at least two selections)")
            cmd.add_argument("--pair", action=WorkspaceSelection, dest="pairs", nargs=2, type=_pair_token,
                             metavar=("OLD", "NEW"), help="match two different root selectors")
            cmd.add_argument("--added-root", action=WorkspaceSelection, dest="pairs",
                             metavar="SELECTOR", help="select an application only in AFTER")
            cmd.add_argument("--removed-root", action=WorkspaceSelection, dest="pairs",
                             metavar="SELECTOR", help="select an application only in BEFORE")
            rows = cmd.add_mutually_exclusive_group()
            rows.add_argument("--limit", type=lambda s: display_bound(s, 1), default=20,
                              help="rows per change list (default 20 or all)")
            rows.add_argument("--summary", action="store_true", help="omit ID and edge change rows")
            cmd.add_argument("--trace", action="append", default=[], metavar="NAME",
                             help="show shortest paths from each application (repeatable)")
            cmd.add_argument("--exit-code", action="store_true",
                             help="return 1 if any selected application changed")
        elif name in ("diff", "graph-diff", "path-diff", "chain-diff", "bundle"):
            _pair_arguments(cmd, allow_saved=name != "bundle")
            cmd.add_argument("--after-root", action=SingleSelector,
                             help="different selector in AFTER (requires --root)")
            if name == "bundle":
                cmd.add_argument("--output", required=True, action=SingleSelector, metavar="FILE",
                                 type=output_file, help="new ZIP path in an existing directory (never overwrites)")
                cmd.add_argument("--limit", type=lambda s: display_bound(s, 1), default=20,
                                 help="rows in each bounded Markdown section (default 20 or all)")
                cmd.add_argument("--trace", action="append", default=[], metavar="NAME",
                                 help="include all versions and consumers of this name (repeatable)")
            elif name == "path-diff":
                cmd.add_argument("--target", required=True, action=SingleSelector, metavar="SELECTOR",
                                 help="one exact dependency or the earlier endpoint with --after-target")
                cmd.add_argument("--after-target", action=SingleSelector, metavar="SELECTOR",
                                 help="pair an endpoint in AFTER with --target in BEFORE")
                cmd.add_argument("--consumers", choices=ORIGINS, action=SingleSelector,
                                 help="compare routes from these consumers, optionally scoped by --root")
                cmd.add_argument("--paths-only", action="store_true",
                                 help="omit per-consumer change rows (requires --consumers)")
                cmd.add_argument("--kind", choices=PATH_KINDS, default="lost",
                                 help="route set to display (default lost)")
                cmd.add_argument("--offset", type=page_offset, default=0, metavar="N",
                                 help="skip this many matching paths (default 0)")
                cmd.add_argument("--limit", type=positive_limit, default=10,
                                 help="paths per page (1–1000, default 10)")
            elif name == "chain-diff":
                cmd.add_argument("--explain", action="store_true",
                                 help="check each chain for regrouped packages, missing links or a longer maximum")
                cmd.add_argument("--kind", choices=PATH_KINDS, action=SingleSelector,
                                 help="longest chain set to display (default lost)")
                cmd.add_argument("--offset", type=page_offset, action=SingleSelector, metavar="N",
                                 help="skip this many matching chains (default 0)")
                cmd.add_argument("--limit", type=positive_limit, action=SingleSelector, metavar="N",
                                 help="chains per page (1–1000, default 10)")
            elif name == "graph-diff":
                cmd.add_argument("--context", type=lambda s: display_bound(s, 0), default=0,
                                 help="hops around changes (default 0, or all for the full union)")
            else:
                mode = cmd.add_mutually_exclusive_group()
                for key, help_text in (
                    ("summary", "show counts instead of global change lists"),
                    ("review", "group changes by dependency and consumer names"),
                    ("cycles", "compare cyclic groups and their internal links"),
                    ("order", "compare dependency layers, group membership and longest chains"),
                    ("impact", "trace consumers upstream of changes in each snapshot"),
                    ("by_branch", "compare first hops and their footprints (explicit or saved roots)"),
                    ("coexistence", "compare duplicate IDs within each branch (explicit or saved roots)"),
                    ("bridges", "compare links whose omission disconnects IDs (explicit or saved roots)"),
                    ("dominators", "compare IDs lost by package removal (explicit or saved roots)"),
                    ("routes", "compare shortest path sets (explicit or saved roots)"),
                ):
                    mode.add_argument("--" + key.replace("_", "-"), action="store_const",
                                      dest="view", const=key, help=help_text)
                cmd.add_argument("--limit", type=lambda s: display_bound(s, 1),
                                 default=argparse.SUPPRESS, metavar="N",
                                 help="rows per detailed view section (default 20, or all)")
                cmd.add_argument("--trace", action="append", default=[], metavar="NAME",
                                 help="explain all versions and consumers of a name (repeatable)")
            status = ("return 1 for any lost or gained longest chain" if name == "chain-diff"
                      else "return 1 if the target's shortest routes changed" if name == "path-diff"
                      else "return 1 for changes and 0 for identical graphs")
            status_flags = cmd.add_mutually_exclusive_group() if name == "diff" else cmd
            status_flags.add_argument("--exit-code", action="store_true", help=status)
            if name == "diff":
                status_flags.add_argument("--order-exit-code", action="store_true",
                                          help="return 1 for any dependency position or longest chain "
                                               "change (requires --order)")
                status_flags.add_argument("--cycle-exit-code", action="store_true",
                                          help="return 1 for any changed cyclic link in scope, "
                                               "regardless of --trace or --limit (requires --cycles)")
        else:
            switch = "--snapshot or --from-bundle" if name == "export" else "--snapshot"
            cmd.add_argument("file", type=Path, help=f"Cargo.lock, a review ZIP with {switch}, "
                             "or a SQLite history with --build")
            source = cmd.add_mutually_exclusive_group()
            source.add_argument("--snapshot", choices=("before", "after"), action=SingleSelector,
                                help="read a verified graph from a review ZIP, using its saved root if present")
            source.add_argument("--build", action=SingleSelector, type=build_index, metavar="N",
                                help="select a build by one-based index from a closed SQLite history, "
                                     "using its saved root if present")
        if name in ("diff", "graph-diff", "path-diff", "chain-diff", "workspace-diff", "export"):
            default_roots = ("Select at least two roots." if name == "workspace-diff" else
                             "Uses saved roots if present. --root replaces both unless --after-root is given.")
            pair_input = cmd.add_mutually_exclusive_group()
            pair_input.add_argument("--from-bundle", action="store_true",
                                    help="compare both graphs in one verified review ZIP. " + default_roots)
            pair_input.add_argument("--from-history", action=SingleSelector, nargs=2,
                                    type=build_index, metavar=("A", "B"),
                                    help="compare builds A and B, in that order, from one SQLite "
                                         "history (one-based). " + default_roots)
        if name == "export":
            cmd.add_argument("--table", choices=tuple(COLUMNS), default="packages",
                             help="choose package inventory (default) or directed links")
            cmd.add_argument("--compare", action=SingleSelector, type=Path, metavar="AFTER",
                             help="compare with a second snapshot using shared numeric IDs")
            cmd.add_argument("--after-root", action=SingleSelector, metavar="SELECTOR",
                             help="select a different root in AFTER (requires a comparison and --root)")
            cmd.add_argument("--changes-only", action="store_true",
                             help="omit unchanged rows in a two-build export")
            cmd.add_argument("--exit-code", action="store_true",
                             help="return 1 for any comparison difference")
        if name == "duplicates":
            cmd.add_argument("--name", action="append", default=[], metavar="NAME",
                             help="include only groups with this bare package name (repeatable)")
            cmd.add_argument("--explain", action="store_true",
                             help="show direct branches and shortest paths (requires --root)")
            cmd.add_argument("--limit", type=positive_limit,
                             help="maximum paths with --explain (1–1000, default 20)")
        if name == "dominators":
            cmd.add_argument("--edges", action="store_true",
                             help="rank individual links by the number of IDs lost without each")
            cmd.add_argument("--edge", action=SingleSelector, nargs=2, type=_pair_token, metavar=("FROM", "TO"),
                             help="show IDs lost or a surviving route for one link (implies --edges)")
            cmd.add_argument("--target", action=SingleSelector, metavar="SELECTOR",
                             help="show unavoidable ancestors and the full list lost without this ID")
            cmd.add_argument("--limit", type=lambda s: display_bound(s, 1), default=20,
                             help="ranking rows to display (default 20 or all)")
        if name == "cover":
            cmd.add_argument("--summary", action="store_true", help="omit group, selection and branch lists")
            cmd.add_argument("--target", action=SingleSelector, metavar="SELECTOR",
                             help="show a shortest path using the first minimum selection")
        if name == "footprint":
            cmd.add_argument("--summary", action="store_true", help="omit the package membership list")
            cmd.add_argument("--target", action=SingleSelector, metavar="SELECTOR",
                             help="show one shortest route through each contributing direct edge")
            cmd.add_argument("--limit", type=positive_limit,
                             help="limit --target path examples (1–1000, default 20)")
        if name == "order":
            cmd.add_argument("--target", action=SingleSelector, metavar="SELECTOR",
                             help="explain a package's earliest and latest layer and longest chains")
            cmd.add_argument("--layer", action=SingleSelector, type=layer_number,
                             metavar="N", help="show one dependency-first layer (one-based, default all)")
            cmd.add_argument("--critical", action="store_true",
                             help="list groups on at least one longest dependency chain")
            cmd.add_argument("--summary", action="store_true",
                             help="omit the group list and chain examples")
            cmd.add_argument("--diagram", action="store_true",
                             help="draw dependency-first groups and shares of longest chains as DOT or JSON")
            cmd.add_argument("--hide-context", action="store_true",
                             help="omit groups and links outside those chains (requires --diagram)")
            cmd.add_argument("--chains", action="store_true",
                             help="page through longest chains, constrained to include --target when given")
            cmd.add_argument("--limit", type=positive_limit, action=SingleSelector, metavar="N",
                             help="chains per page (1–1000, default 10, requires --chains)")
            cmd.add_argument("--offset", type=page_offset, action=SingleSelector, metavar="N",
                             help="number of chains to skip (default 0, requires --chains)")
        if name == "stats":
            cmd.add_argument("--top", type=positive_limit, default=5, metavar="N",
                             help="entries in each degree ranking (1–1000, default 5)")
        if name == "tree":
            cmd.add_argument("--invert", action=SingleSelector, metavar="TARGET",
                             help="start at TARGET and expand its consumers")
            cmd.add_argument("--depth", type=lambda s: display_bound(s, 0), default=20,
                             help="last visible depth, starting at zero (default 20, or all)")
            cmd.add_argument("--limit", type=lambda s: display_bound(s, 1), default=2000,
                             help="maximum rows including the start (default 2000, or all)")
            cmd.add_argument("--ascii", action="store_true", help="use ASCII tree connectors")
        if name == "disjoint":
            cmd.add_argument("target", help="package at the end of the routes")
            cmd.add_argument("--mode", choices=MODES, default="edges",
                             help="forbid shared links (default) or shared intermediate packages")
            cmd.add_argument("--limit", type=lambda s: display_bound(s, 1), default=20,
                             help="paths to display (default 20 or all, cut always complete)")
        if name in ("why", "impact", "cycle"):
            cmd.add_argument("target", help="cycle anchor" if name == "cycle" else
                             "package to explain, e.g. codec@1.0.0")
            kind = {"why": "paths", "impact": "consumer paths", "cycle": "cycles"}[name]
            cap = 10 if name == "cycle" else 20
            if name == "cycle":
                cmd.add_argument("--limit", type=lambda s: display_bound(s, 1), default=argparse.SUPPRESS,
                                 help="cycles to show (default 10). Use 1–1000 for path searches, "
                                      "any positive integer or all for --disjoint")
            else:
                cmd.add_argument("--limit", type=positive_limit, default=cap,
                                 help=f"maximum {kind} to print (1–1000, default {cap})")
        if name == "impact":
            starts = cmd.add_mutually_exclusive_group()
            starts.add_argument("--routes", choices=ORIGINS, action=SingleSelector,
                                help="page all shortest routes from these consumers")
            starts.add_argument("--consumer", action="append", default=[], metavar="SELECTOR",
                                help="page routes from one in-scope ID (repeatable)")
            cmd.add_argument("--offset", type=page_offset, action=SingleSelector, metavar="N",
                             help="skip N routes across consumers (implies --routes local)")
            cmd.add_argument("--paths-only", action="store_true",
                             help="omit the consumer inventory (implies --routes local)")
        if name in ("why", "cycle"):
            hint = " (implies --count)" if name == "why" else ""
            cmd.add_argument("--branches", action="store_true",
                             help="count shortest routes through every direct branch" + hint)
            cmd.add_argument("--via", action=SingleSelector, metavar="SELECTOR",
                             help="require this direct dependency as the first hop")
            if name == "why":
                cmd.add_argument("--count", action="store_true",
                                 help="include the exact number of shortest paths")
            kind = cmd.add_mutually_exclusive_group()
            if name == "cycle":
                kind.add_argument("--diagram", action="store_true",
                                  help="draw the original component and annotate return routes in DOT or JSON")
                kind.add_argument("--disjoint", action=SingleSelector, choices=MODES,
                                  help="find independent cycles and a minimum cut that preserves the anchor")
            kind.add_argument("--offset", type=page_offset, metavar="N",
                              help="skip N shortest paths without enumerating them" + hint)
            kind.add_argument("--alternatives", action="store_true",
                              help="include longer simple paths in length order up to --limit")
            cmd.add_argument("--max-extra-hops", type=lambda s: display_bound(s, 0), metavar="N",
                             default=argparse.SUPPRESS,
                             help="allow at most N extra edges above shortest (requires --alternatives)")
            cmd.add_argument("--mandatory", action="store_true",
                             help="show intermediate packages and edges used by every route")
        if name == "simulate":
            cmd.add_argument("--limit", type=positive_limit, default=20,
                             help="limit surviving example paths (1–1000, default 20)")
            cmd.add_argument("--summary", action="store_true", help="show only counts and exclusions")
        if name == "sources":
            cmd.add_argument("--summary", action="store_true", help="omit individual package lists")
        if name == "graph":
            cmd.add_argument("--target", action=SingleSelector, metavar="SELECTOR",
                             help="show the target and its ancestors inside the original scope")
        if name in ("why", "cycle", "disjoint", "simulate", "graph"):
            cmd.add_argument("--avoid", action="append", default=[], metavar="PACKAGE",
                             help="simulate omitting this package (repeatable)")
            cmd.add_argument("--avoid-edge", action="append", default=[], nargs=2, type=_pair_token,
                             metavar=("FROM", "TO"),
                             help="simulate omitting a directed dependency (repeatable)")
        if name == "workspace":
            cmd.add_argument("--root", action="append", required=True, metavar="SELECTOR",
                             help="select one consuming package (repeat for each root)")
            cmd.add_argument("--summary", action="store_true", help="omit individual dependency rows")
            cmd.add_argument("--trace", action="append", default=[], metavar="NAME",
                             help="trace all versions of a package name for every root")
        elif name not in ("roots", "demo", "verify", "workspace-diff"):
            whole = ("diff", "graph-diff", "bundle", "duplicates", "history", "impact", "sources", "stats", "cycle", "export")
            default = "whole file" if name in whole else "inferred local root"
            if name in ("diff", "graph-diff", "chain-diff", "export", "history", "order"):
                default = "saved roots if present, otherwise whole file"
            elif name == "path-diff":
                default = "saved roots, otherwise whole file with --consumers or required"
            elif name == "graph":
                default = "whole file unless exclusions require a root"
            elif name == "tree":
                default = "inferred root, whole file with --invert"
            cmd.add_argument("--root", action=SingleSelector, metavar="SELECTOR",
                             help=f"restrict to NAME[@VERSION][::SOURCE] (default: {default})")
        cmd.add_argument("--alias-sources", action="store_true",
                         help="alias raw source strings. Previously stored aliases keep their labels")
        output = cmd
        if name in ("export", "history"):
            output = cmd.add_mutually_exclusive_group()
            output.add_argument("--csv", action="store_true",
                                help="write CSV with a header (default for tables)")
        elif name in ("diff", "path-diff", "chain-diff", "workspace-diff"):
            output = cmd.add_mutually_exclusive_group()
            detail = " (default view is --review)" if name == "diff" else ""
            output.add_argument("--markdown", action="store_true",
                                help="render the selected view in Markdown" + detail)
        output.add_argument("--json", action="store_true", help="emit one JSON document")
    return commands.choices["history"] if history_only else main


def run(args: argparse.Namespace) -> tuple[dict | Table, Collection[Package]]:
    if args.command == "demo":
        if args.list_samples:
            return {"examples": [{"name": k, "description": v} for k, v in SAMPLES.items()]}, ()
        return demo()
    if args.command == "verify":
        if args.history:
            from .history_check import verify_history

            if args.file == STDIN:
                raise OptionError("--history needs a named SQLite history file")
            if STDIN in args.against:
                raise OptionError("--against needs a named SQLite history file")
            report, ids = verify_history(args.file, args.list_builds)
            if args.against:
                from .history_against import check_sources

                report.update(check_sources(args.file, args.against, report["lineage_count"]))
            return report, ids
        if args.against:
            raise OptionError("--against requires --history")
        if args.list_builds:
            raise OptionError("--list-builds requires --history")
        review = _bundle_input(args.file)
        return review.summary(), review.before.dependencies.keys() | review.after.dependencies.keys()
    if args.command == "history":
        if args.from_history:
            if len(args.files) != 1 or args.files[0] == STDIN:
                raise OptionError("--from-history requires one named SQLite history")
        elif args.build:
            raise OptionError("history --build requires --from-history")
        elif len(args.files) < 2:
            raise InputError("history needs at least two lockfiles in chronological order")
        if args.files.count(STDIN) > 1:
            raise InputError("standard input (-) can be supplied only once")
        if args.order_exit_code and not args.order:
            raise OptionError("--order-exit-code requires --order")
        if args.cycle_exit_code and not args.cycles:
            raise OptionError("--cycle-exit-code requires --cycles")
        if args.route_exit_code and args.routes is None:
            raise InputError("--route-exit-code requires --routes")
        if args.target_at and args.routes is None:
            raise InputError("--target-at requires --routes")
        if args.csv and args.database:
            raise OutputError("--csv cannot be combined with --database. Use --json for the receipt")
        if args.csv and args.table is None:
            raise InputError("history --csv requires --table")
        table = "database" if args.database else args.table
        if table and (args.summary or hasattr(args, "limit") or args.name or args.trace):
            option = "--database" if args.database else "--table"
            raise InputError(f"{option} cannot be combined with --summary, --limit, --name or --trace")
        identities: set[Package] = set()

        def snapshots() -> Iterator[Lockfile]:
            for index, file in enumerate(args.files, 1):
                try:
                    graph = _load(file)
                except InputError as exc:
                    raise InputError(f"snapshot {index}: {exc}") from exc
                if table is None:
                    identities.update(graph.dependencies)
                yield graph

        if hasattr(args, "limit") and not (args.lifetimes or args.events or args.consumers
                                           or args.cycles or args.order):
            raise InputError("--limit requires --lifetimes or --events or --consumers or --cycles or --order")
        if args.database:
            from .history_database import check_destination, write_database

            check_destination(args.database)
        if args.from_history:
            result, keys = _history_replay(args, table)
            if args.database:
                return write_database(result, args.database, alias=args.alias_sources), ()
            return result, keys
        result = _history_analysis(args, table, snapshots(), len(args.files))
        rows = result.snapshots if isinstance(result, HistoryTable) else result["snapshots"]
        for item, file in zip(rows, args.files, strict=True):
            item["file"] = "<stdin>" if file == STDIN else file.name
        if args.database:
            return write_database(result, args.database, alias=args.alias_sources), ()
        return result, result.ids.keys() if isinstance(result, HistoryTable) else identities
    history_pair = getattr(args, "from_history", None)
    saved_pair = getattr(args, "from_bundle", False) or history_pair is not None
    comparing = args.command == "export" and (args.compare is not None or saved_pair)
    if comparing and args.build is not None:
        raise OptionError("--build cannot be combined with --compare, --from-bundle or --from-history")
    if comparing and args.snapshot is not None:
        raise OptionError("--snapshot cannot be combined with --compare, --from-bundle or --from-history")
    if args.command == "export" and not comparing:
        if args.after_root is not None or args.changes_only or args.exit_code:
            raise InputError("--after-root, --changes-only and --exit-code require --compare, --from-bundle or --from-history")
    if args.command in ("diff", "graph-diff", "path-diff", "chain-diff", "workspace-diff", "bundle") or comparing:
        before, after = (args.file, args.compare) if comparing else (args.before, args.after)
        if history_pair and after is not None:
            raise OptionError("--from-history takes one SQLite file and cannot use AFTER or --compare")
        if saved_pair and after is not None:
            raise InputError("--from-bundle takes one review ZIP and cannot be combined with AFTER or --compare")
        if not saved_pair and after is None:
            raise OptionError("provide two Cargo.lock files, one review ZIP with --from-bundle "
                              "or one SQLite file with --from-history A B")
        if before == after == STDIN:
            raise InputError("standard input (-) can be supplied only once")
        if history_pair:
            from .history_reader import read_pair

            if before == STDIN:
                raise OptionError("--from-history needs a named SQLite history file")
            saved = read_pair(before, *history_pair)
        else:
            saved = _bundle_input(before) if saved_pair else None
        metadata = saved.comparison_metadata() if saved else {}
        if args.command == "workspace-diff":
            if not args.pairs or len(args.pairs) < 2:
                raise InputError("workspace-diff needs at least two root selections")
            old, new = (saved.before, saved.after) if saved else (_load(before), _load(after))
            result = workspace_diff(old, new, resolve_pairs(old, new, args.pairs),
                                    limit=args.limit, summary=args.summary, trace=args.trace)
            return {**result, **metadata}, old.dependencies.keys() | new.dependencies.keys()
        if args.after_root is not None and args.root is None:
            raise InputError("--after-root requires --root")
        rooted = args.root is not None or (saved and saved.before_root is not None)
        if args.command == "path-diff" and not args.consumers:
            if args.paths_only:
                raise InputError("--paths-only requires --consumers")
            if not rooted:
                raise InputError("path-diff requires --root or saved roots, or use --consumers")
        if args.command == "diff":
            view = args.view or ("review" if args.markdown else None)
            if args.order_exit_code and view != "order":
                raise OptionError("--order-exit-code requires --order")
            if args.cycle_exit_code and view != "cycles":
                raise OptionError("--cycle-exit-code requires --cycles")
            if view in ("by_branch", "coexistence", "routes", "dominators", "bridges") and not rooted:
                raise InputError(f"--{view.replace('_', '-')} requires --root")
            if hasattr(args, "limit") and view in (None, "summary"):
                raise InputError("--limit requires --review, --impact, --cycles, --order, --by-branch, --coexistence, --routes, --dominators, --bridges "
                                 "or a full Markdown review")
        selector = args.root if args.after_root is None else args.after_root
        if saved:
            old, new = saved.before, saved.after
            old_root, new_root = saved.before_root, saved.after_root
            if args.root is not None:
                old_root = _comparison_root(old, args.root, "before", before)
                new_root = _comparison_root(new, selector, "after", before)
        else:
            old, old_root = _comparison_input(before, args.root, "before")
            new, new_root = _comparison_input(after, selector, "after")
        if args.command == "bundle":
            from .bundle import bundle

            delta = Comparison(old, new, old_root, new_root)
            receipt = bundle(delta, args.output, alias=args.alias_sources, trace=args.trace,
                             limit=args.limit)
            return receipt, ()
        if comparing:
            delta = Comparison(old, new, old_root, new_root)
            table = ComparisonTable(delta, args.table, args.changes_only, metadata=metadata,
                                    package_ids=saved.package_ids if saved else None)
            return table, table.ids.keys()
        if args.command == "path-diff":
            delta = Comparison(old, new, old_root, new_root)
            target, later = _path_targets(delta, args)
            if args.consumers:
                result = consumer_diff(delta, target, mode=args.consumers, kind=args.kind,
                                       offset=args.offset, limit=args.limit, paths_only=args.paths_only,
                                       after_target=later)
            else:
                result = path_diff(delta, target, kind=args.kind, offset=args.offset, limit=args.limit,
                                   after_target=later)
        elif args.command == "chain-diff":
            from .chain_diff import chain_diff

            result = chain_diff(Comparison(old, new, old_root, new_root), kind=args.kind or "lost",
                                offset=args.offset or 0, limit=args.limit or 10, explain=args.explain)
        elif args.command == "graph-diff":
            result = graph_diff(old, new, old_root, new_root, context=args.context)
        else:
            options = {view: True} if view else {}
            result = reports.diff(old, new, old_root, new_root, trace=args.trace,
                                  limit=getattr(args, "limit", 20), **options)
        if saved and saved.before_root and args.command == "diff":
            requested = dict.fromkeys(args.trace)
            recorded = set(metadata.get("recorded_traces", ()))
            metadata["partial_trace_context"] = [name for name in requested if name not in recorded]
        identities = saved.identities() if saved else old.dependencies.keys() | new.dependencies.keys()
        return {**result, **metadata}, identities
    metadata = {}
    package_ids = None
    if args.build is not None:
        from .history_reader import open_history

        if args.file == STDIN:
            raise OptionError("--build needs a named SQLite history file")
        with open_history(args.file) as reader:
            stored = reader.build(args.build)
            graph, selected = stored.graph, stored.root
            metadata = {**reader.metadata(), "build": stored.index,
                        "selected_root": selected.record() if selected else None}
            if args.command == "export":
                package_ids = stored.package_ids
        del stored
    elif args.snapshot is not None:
        saved = _bundle_input(args.file)
        graph = getattr(saved, args.snapshot)
        selected = getattr(saved, args.snapshot + "_root")
        metadata = {
            "snapshot": args.snapshot, "bundle_version": saved.manifest["version"],
            "selected_root": selected.record() if selected else None,
            "archive_sources_aliased": saved.manifest["sources_aliased"],
            "sources_aliased": saved.manifest["sources_aliased"],
        }
        if args.command == "export":
            package_ids = saved.package_ids
        del saved
    else:
        graph = _load(args.file)
        selected = None
    if selected and args.command not in ("roots", "workspace") and args.root is None:
        args = argparse.Namespace(**vars(args))
        args.root = selected.selector
    if args.command == "export":
        root = graph.select(args.root) if args.root is not None else None
        table = ExportTable(graph, root, args.table, metadata=metadata, package_ids=package_ids)
        return table, graph.dependencies.keys()
    if args.command == "roots":
        result = reports.roots(graph)
    elif args.command == "cycle":
        from .cycle_paths import cycle_cuts, cycle_paths

        if args.diagram and (hasattr(args, "limit") or args.branches):
            raise OptionError("--diagram draws the full component and cannot use --limit or --branches")
        if not hasattr(args, "limit"):
            args.limit = 10
        if args.disjoint and (args.via is not None or args.branches or args.mandatory):
            raise OptionError("--disjoint cannot be combined with --via, --branches or --mandatory")
        if not args.disjoint and (args.limit is None or args.limit > 1000):
            raise OptionError("cycle path --limit must be 1–1000. Use --disjoint for larger sets")
        if hasattr(args, "max_extra_hops") and not args.alternatives:
            raise OptionError("--max-extra-hops requires --alternatives")
        root = graph.select(args.root) if args.root is not None else None
        scope = reports.scope_of(graph, root) if root else None
        anchor = graph.select(args.target, scope, require_scope=True)

        def eligible(selector: str, candidates: Collection[Package], message: str) -> Package:
            matches = graph.candidates(selector)
            if matches and not any(p in candidates for p in matches):
                raise InputError(message)
            return graph.select(selector, candidates, require_scope=True)

        via = None
        if args.via is not None:
            via = eligible(args.via, graph.dependencies[anchor],
                           "--via must select a direct dependency of the cycle anchor")
        reachable = reports.scope_of(graph, anchor) if args.avoid or args.avoid_edge else set()
        outside = "exclusion is outside the cycle anchor's reachable graph"
        avoid = [eligible(s, reachable, outside) for s in args.avoid]
        edges = []
        for p, q in args.avoid_edge:
            parent = eligible(p, reachable, outside)
            child = eligible(q, graph.dependencies[parent], f"no edge from {parent.selector} to {q!r}")
            edges.append((parent, child))
        if args.diagram:
            from .cycle_diagram import cycle_diagram

            result = cycle_diagram(graph, anchor, root=root, via=via, avoid=avoid, avoid_edges=edges)
        elif args.disjoint:
            result = cycle_cuts(graph, anchor, root=root, mode=args.disjoint, limit=args.limit,
                                avoid=avoid, avoid_edges=edges)
        else:
            result = cycle_paths(graph, anchor, root=root, via=via, branches=args.branches,
                                 mandatory=args.mandatory, limit=args.limit, offset=args.offset or 0,
                                 alternatives=args.alternatives,
                                 max_extra_hops=getattr(args, "max_extra_hops", None),
                                 avoid=avoid, avoid_edges=edges)
    elif args.command == "dominators":
        root = graph.root(args.root)
        scope = reports.scope_of(graph, root) if args.target or args.edge else None
        target = graph.select(args.target, scope) if args.target is not None else None
        edge = ((graph.select(args.edge[0], scope), graph.select(args.edge[1], scope))
                if args.edge is not None else None)
        result = dominators(graph, root, target=target, limit=args.limit,
                            edges=args.edges, edge=edge)
    elif args.command == "cover":
        from .cover import cover

        root = graph.root(args.root)
        target = (graph.select(args.target, reports.scope_of(graph, root), require_scope=True)
                  if args.target is not None else None)
        result = cover(graph, root, target=target, summary=args.summary)
    elif args.command == "footprint":
        if args.limit is not None and args.target is None:
            raise InputError("--limit requires --target")
        root = graph.root(args.root)
        target = (graph.select(args.target, reports.scope_of(graph, root))
                  if args.target is not None else None)
        result = footprint(graph, root, summary=args.summary, target=target, limit=args.limit or 20)
    elif args.command == "tree":
        if args.invert is None:
            root, invert = graph.root(args.root), None
        else:
            root = graph.select(args.root) if args.root is not None else None
            scope = reports.scope_of(graph, root) if root else None
            invert = graph.select(args.invert, scope)
        result = tree(graph, root, invert=invert, depth=args.depth, limit=args.limit)
    elif args.command == "workspace":
        result = workspace(graph, [graph.select(s) for s in args.root],
                           summary=args.summary, trace=args.trace)
    elif args.command == "deps":
        result = reports.deps(graph, graph.root(args.root))
    elif args.command in ("why", "disjoint", "simulate", "graph"):
        need_root = args.command != "graph" or args.root is not None or args.avoid or args.avoid_edge
        root = graph.root(args.root) if need_root else None
        scope = reports.scope_of(graph, root) if root else None
        avoid = [graph.select(s, scope) for s in args.avoid]
        edges = [(graph.select(a, scope), graph.select(b, scope)) for a, b in args.avoid_edge]
        if args.command == "why":
            if hasattr(args, "max_extra_hops") and not args.alternatives:
                raise InputError("--max-extra-hops requires --alternatives")
            via = select_via(graph, root, args.via) if args.via is not None else None
            # A branch can disambiguate a target that has several source or
            # version variants elsewhere. Resolve before applying exclusions.
            visible = scope
            if via is not None:
                visible = set(distances(via, graph.dependencies, scope - {root}))
            target = graph.select(args.target, visible)
            result = reports.why(graph, root, target, args.limit, avoid=avoid,
                                 avoid_edges=edges, mandatory=args.mandatory,
                                 count=args.count, offset=args.offset,
                                 branches=args.branches, via=via, alternatives=args.alternatives,
                                 max_extra_hops=getattr(args, "max_extra_hops", None))
        elif args.command == "disjoint":
            target = graph.select(args.target, scope)
            result = disjoint(graph, root, target, mode=args.mode, limit=args.limit,
                              avoid=avoid, avoid_edges=edges)
        elif args.command == "graph":
            target = graph.select(args.target, scope) if args.target is not None else None
            result = diagram(graph, root, target, avoid=avoid, avoid_edges=edges)
        else:
            result = simulate(graph, root, avoid=avoid, avoid_edges=edges,
                              limit=args.limit, summary=args.summary)
    elif args.command == "impact":
        root = graph.select(args.root) if args.root is not None else None
        scope = reports.scope_of(graph, root) if root else None
        target = graph.select(args.target, scope)
        selected = [graph.select(value, scope, require_scope=True) for value in args.consumer]
        result = reports.impact(graph, root, target, args.limit, routes=args.routes,
                                selected=selected, offset=args.offset, paths_only=args.paths_only)
    else:
        root = graph.select(args.root) if args.root is not None else None
        if args.command == "order":
            from .order import dependency_order

            scope = reports.scope_of(graph, root) if root and args.target is not None else None
            target = graph.select(args.target, scope, require_scope=True) if args.target is not None else None
            if args.diagram:
                from .order_diagram import order_diagram

                if (args.summary or args.critical or args.layer is not None or args.chains
                        or args.limit is not None or args.offset is not None):
                    raise OptionError("--diagram uses --target or --hide-context, "
                                      "and cannot combine with layer filters, --summary or paging")
                result = order_diagram(graph, root, target=target, hide_context=args.hide_context)
            else:
                if args.hide_context:
                    raise OptionError("--hide-context requires --diagram")
                result = dependency_order(graph, root, target=target, layer=args.layer,
                                          critical=args.critical, summary=args.summary,
                                          chains=args.chains, limit=args.limit, offset=args.offset)
        elif args.command == "stats":
            result = stats(graph, root, top=args.top)
        elif args.command == "sources":
            result = sources(graph, root, summary=args.summary)
        else:
            if args.limit is not None and not args.explain:
                raise InputError("--limit requires --explain")
            result = reports.duplicates(graph, root, explain=args.explain, names=args.name,
                                        limit=args.limit or 20)
    result.update(metadata)
    return result, graph.dependencies.keys()


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "history":
        # The top-level parser has subcommands, so only the child can use
        # intermixed parsing for FILE ... separated by options.
        args = parser(history_only=True).parse_intermixed_args(
            argv[1:], namespace=argparse.Namespace(command="history"))
    else:
        args = parser(selected=argv[0] if argv else None).parse_args(argv)
    try:
        if args.command == "demo" and args.emit:
            if args.json or args.alias_sources:
                raise InputError("--emit writes raw lockfile bytes and cannot use report options")
            payload = read_sample(args.emit)
            if hasattr(sys.stdout, "buffer"):
                sys.stdout.buffer.write(payload)
            else:
                sys.stdout.write(payload.decode("utf-8"))
            return 0
        result, identities = run(args)
        if isinstance(result, Table):
            if not args.json:
                result.write_csv(sys.stdout, alias=args.alias_sources and not result.already_aliased)
                return int(args.exit_code and result.changed)
            result = result.report()
        if args.alias_sources and not result.get("sources_aliased"):
            result = alias_sources(result, identities)
        if args.json:
            print(json.dumps({"schema_version": 1, "command": args.command, **result}, indent=2))
        elif args.command == "workspace-diff" and args.markdown:
            from .workspace_markdown import workspace_markdown

            print(workspace_markdown(result))
        elif args.command == "chain-diff" and args.markdown:
            from .markdown import chain_markdown

            print(chain_markdown(result))
        elif args.command == "path-diff" and args.markdown:
            from .markdown import path_markdown

            print(path_markdown(result))
        elif args.command == "diff" and args.markdown:
            from .markdown import markdown

            print(markdown(result))
        elif args.command == "order" and args.diagram:
            from .order_diagram import order_dot

            print(order_dot(result))
        elif args.command == "cycle" and args.diagram:
            from .cycle_diagram import cycle_dot

            print(cycle_dot(result))
        elif args.command == "graph":
            print(dot(result))
        elif args.command == "graph-diff":
            print(diff_dot(result))
        else:
            ascii_only = args.command == "tree" and args.ascii
            if args.command == "tree" and not ascii_only:
                try:
                    "│├──└".encode(getattr(sys.stdout, "encoding", None) or "utf-8")
                except UnicodeEncodeError:
                    ascii_only = True
            for line in text_lines(args.command, result, identities, ascii_only=ascii_only):
                print(line)
        if args.command == "diff" and args.order_exit_code:
            return int(result["order"]["changed"])
        if args.command == "diff" and args.cycle_exit_code:
            return int(result["cycles"]["changed"])
        if args.command == "history" and args.order_exit_code:
            return int(result["order_history"]["changed"])
        if args.command == "history" and args.cycle_exit_code:
            return int(result["cycle_history"]["changed"])
        if args.command == "history" and args.route_exit_code:
            return int(result["route_history"]["changed"])
        return int(getattr(args, "exit_code", False) and result["changed"])
    except (OutputError, OptionError) as exc:
        print(f"lockpaths: {exc}", file=sys.stderr)
        return 2
    except InputError as exc:
        if args.alias_sources:
            print("lockpaths: cannot produce report. Input details hidden by --alias-sources.",
                  file=sys.stderr)
        else:
            print(f"lockpaths: {exc}", file=sys.stderr)
        return 2
