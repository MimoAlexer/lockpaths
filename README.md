# Lockpaths

Explain a Cargo.lock snapshot and compare it with another build. Lockpaths reads local files, resolves package identities and follows dependency edges. It runs with the Python 3.11+ standard library. Neither Cargo nor an Internet connection is required.

## Try the bundled example

Unzip the source and change into its top-level directory. Run the demo for a guided report or try the individual commands below. On Windows, `py -3` can replace `python3` when it points to a compatible interpreter.

```sh
python3 -m lockpaths --version
python3 -m lockpaths demo --alias-sources
python3 -m lockpaths deps examples/before.lock --root app
python3 -m lockpaths why examples/before.lock codec@1.0.0 --root app
python3 -m lockpaths duplicates examples/before.lock --root app
python3 -m lockpaths diff examples/before.lock examples/after.lock --root app
```

The first snapshot has three direct and four transitive dependencies. Two imports bring in the older codec. The `why` command prints both shortest paths.

```text
app@0.4.0 -> codec@1.0.0
Required by: capture@0.8.0, export@0.6.0
Shortest paths (depth 2)
  app@0.4.0 -> capture@0.8.0 -> codec@1.0.0
  app@0.4.0 -> export@0.6.0 -> codec@1.0.0
```

The second snapshot uses only `codec@2.0.0`. The root now imports `bits` directly. The Git revision for `stamp` also changes, even though its version stays at `0.3.0`. The graph moves from eight packages to seven and replaces four edges.

![Build comparison with the new direct link to bits, removal of codec version 1 and a Git revision change for stamp.](docs/changes.svg)

[Generate this comparison](docs/examples.md#draw-a-build-comparison) with `graph-diff` or [review changes by package name](docs/examples.md#review-changes-by-name) with `diff --review`.

[Open the Markdown review](docs/review.md) to see the same changes in a form you can save for a pull request. Reproduce it with `diff --markdown` using the [export examples](docs/examples.md#write-a-markdown-review). For several applications, see the [workspace review](docs/workspace-review.md).

To collect a Markdown review, a full JSON comparison, two joinable CSV tables and a graph in [one review ZIP](docs/examples.md#package-an-offline-review), choose a new output filename.

```sh
python3 -m lockpaths bundle examples/before.lock examples/after.lock --root app --trace codec --alias-sources --output review.zip
python3 -m lockpaths verify review.zip
python3 -m lockpaths why review.zip codec@1.0.0 --snapshot before
python3 -m lockpaths diff review.zip --from-bundle --review --trace codec
```

You can [query a saved graph](docs/examples.md#query-either-saved-graph) without the original files. Use `--snapshot before` or `--snapshot after` on single-graph commands. To [revisit both builds](docs/examples.md#revisit-both-builds), use `--from-bundle` with `diff`, `path-diff`, `chain-diff`, `graph-diff`, `workspace-diff` or `export`.

## Run against your own lockfile

From the source directory, build the portable command, installable wheel and source ZIP. Try the built-in catalog.

```sh
python3 tools/build_release.py
python3 dist/lockpaths-1.69.0.pyz demo --list
```

Copy `dist/lockpaths-1.69.0.pyz` alongside your own `Cargo.lock`, change into that directory and run the commands below. You can also use an absolute path to the `.pyz` from any directory.

```sh
python3 lockpaths-1.69.0.pyz roots Cargo.lock
python3 lockpaths-1.69.0.pyz duplicates Cargo.lock
```

To run `lockpaths` as an installed command, use the [optional offline wheel](docs/examples.md#install-the-optional-wheel) in a Python virtual environment. The `.pyz` needs no installation.

For a workspace, use `--root NAME` to select an application. Qualify ambiguous names as `NAME@VERSION` or `NAME@VERSION::SOURCE`. See [package selection](docs/examples.md#choose-the-right-package).

Every command that reads a lockfile accepts `-` in one file position to read a UTF-8 lockfile from standard input. See [piped input](docs/examples.md#read-a-snapshot-from-standard-input).

## Commands

| Command | Result | Default scope |
| --- | --- | --- |
| [`demo`](docs/examples.md#try-the-portable-demo) | Four example reports, a sample list or a raw synthetic lockfile | Built-in examples |
| [`cycle FILE PACKAGE`](docs/examples.md#explain-cycles-through-one-package) | [Draw return routes](docs/examples.md#draw-cycles-through-a-package), page shortest cycles and find a [minimum cut through one package](docs/examples.md#separate-independent-cycles) | Whole file |
| [`stats FILE`](docs/examples.md#get-the-shape-of-a-lockfile) | Counts, disconnected groups, cycle examples and direct-link rankings | Whole file |
| [`order FILE`](docs/examples.md#put-dependencies-first) | [Dependency layers and diagrams](docs/examples.md#draw-dependency-layers), cyclic groups, [pages of longest chains](docs/examples.md#page-through-longest-chains) and slack for a selected package | Whole file |
| [`roots FILE`](docs/examples.md#choose-the-right-package) | Local packages, incoming edge counts and the inferred root | Whole file |
| [`deps FILE`](docs/examples.md#choose-the-right-package) | Direct dependencies and transitive-only packages with minimum depths | Inferred root |
| [`dominators FILE`](docs/examples.md#rank-single-package-removals) | Rank package or [link removals](docs/examples.md#rank-single-link-removals) by the number of dependencies disconnected | Inferred root |
| [`cover FILE`](docs/examples.md#preserve-reachability-with-fewer-direct-links) | Minimum sets of direct links that still reach every package and one route to a target | Inferred root |
| [`footprint FILE`](docs/examples.md#measure-each-direct-dependency) | Shared and exclusive package IDs for each direct edge, with optional paths | Inferred root |
| [`tree FILE`](docs/examples.md#read-a-tree-in-the-terminal) | Forward dependencies or a reverse tree with shared and cycle markers | Inferred root, or whole file for reverse trees |
| [`why FILE TARGET`](docs/examples.md#check-an-alternate-route) | Immediate dependents, [first hops](docs/examples.md#follow-one-direct-branch), [paging](docs/examples.md#page-through-shortest-paths) and [longer routes](docs/examples.md#list-longer-routes) | Inferred root |
| [`disjoint FILE TARGET`](docs/examples.md#find-independent-routes) | Maximum routes sharing no edges or intermediate packages and one minimum cut | Inferred root |
| [`impact FILE TARGET`](docs/examples.md#find-every-consumer-across-a-workspace) | All direct and transitive consumers, one example per local package or [pages of tied shortest routes](docs/examples.md#page-routes-from-several-consumers) | Whole file |
| [`simulate FILE --avoid PKG`](docs/examples.md#simulate-removing-a-dependency) | Effect of removing packages or edges on the full dependency tree | Inferred root |
| [`graph FILE`](docs/examples.md#export-a-graph) | Graphviz DOT or structured nodes and edges, with optional removal overlays | Whole file, or an inferred root for exclusions |
| [`export FILE`](docs/examples.md#join-package-and-edge-tables) | Package and edge tables for a snapshot or [two builds](docs/examples.md#export-a-build-comparison), in CSV or JSON | Whole file |
| [`workspace FILE --root A --root B`](docs/examples.md#compare-several-applications) | Compare exact dependencies across applications | At least two explicit roots |
| [`workspace-diff BEFORE AFTER`](docs/examples.md#compare-applications-across-builds) | Track dependency and edge changes across applications, including renamed or one-sided roots | At least two explicit selections |
| [`sources FILE`](docs/examples.md#inspect-package-origins) | Exact source identifiers, package counts and links across sources | Whole file |
| [`duplicates FILE`](docs/examples.md#explain-duplicate-versions) | Version groups, same-version source variants and explanations by branch. [Compare overlaps across builds](docs/examples.md#compare-duplicate-versions-within-a-branch) | Whole file |
| [`diff BEFORE AFTER`](docs/examples.md#read-a-comparison) | Compare IDs, roles, checksums and edges. Compare [dependency order and longest chains](docs/examples.md#compare-dependency-order). Follow [cyclic groups](docs/examples.md#compare-dependency-cycles), [upstream consumers](docs/examples.md#trace-consumers-of-a-change), [shortest routes](docs/examples.md#compare-shortest-routes), [package removals](docs/examples.md#compare-package-removal-effects), [link removals](docs/examples.md#compare-reachability-bridges) or [direct branches](docs/examples.md#compare-direct-branches) | Both files |
| [`chain-diff BEFORE AFTER`](docs/examples.md#page-through-changed-longest-chains) | Inspect lost, retained and gained longest chains and [explain each result](docs/examples.md#explain-why-a-chain-changed) | Both files |
| [`path-diff BEFORE AFTER --target ID`](docs/examples.md#page-through-changed-routes) | Page through lost, retained or gained shortest routes from one application or [many consumers](docs/examples.md#compare-routes-from-several-consumers), including [version upgrades](docs/examples.md#follow-a-dependency-upgrade) | Explicit or saved roots, whole files with `--consumers` |
| [`bundle BEFORE AFTER --output FILE`](docs/examples.md#package-an-offline-review) | Write a reproducible ZIP of comparison reports and print its receipt | Both files |
| [`verify FILE`](docs/examples.md#check-a-review-archive) | Check a review ZIP or [verify every build](docs/examples.md#check-and-list-saved-builds) in a SQLite history | ZIP or SQLite |
| [`graph-diff BEFORE AFTER`](docs/examples.md#draw-a-build-comparison) | DOT or JSON showing which dependencies and links changed | Changed packages and edge endpoints |
| [`history A B [C ...]`](docs/examples.md#track-a-sequence-of-builds) | [Changes through an application rename](docs/examples.md#follow-a-renamed-application), [continuous and restored paths](docs/examples.md#trace-paths-through-a-rollback) for [one or more consumers](docs/examples.md#follow-many-consumers-through-a-release-series), [longest-chain history](docs/examples.md#track-dependency-order-through-a-rollback), [cycle history](docs/examples.md#track-cycles-through-a-rollback), [package and link lifetimes](docs/examples.md#find-when-a-package-or-link-was-present), [joinable tables](docs/examples.md#join-history-tables) and a [SQLite database](docs/examples.md#query-a-local-history-database) | All files in input order |

Use `--help` on any command. Append `--json` for structured reports. The `demo --emit` option writes raw TOML. Each JSON document has `schema_version` and `command`. Package objects include `name`, `version` and `source`. The source is null for a local package. See [report fields and algorithms](docs/reports.md).

See [worked examples](docs/examples.md) and the [change log](docs/changes.md). Use `--alias-sources` for shorter display labels. Other fields can still identify the project.

Successful commands return 0. With `--exit-code`, `diff`, `bundle`, `workspace-diff`, two-build `export` and `graph-diff` return 1 for a difference and `history` returns 1 for any changed step, including a rollback. Use `--order --order-exit-code` on `diff` or `history` for changes to positions or longest chains. Use `--cycles --cycle-exit-code` on `diff` or `history` to return 1 only when a cyclic link changes. For just the shortest paths in a `history --routes` report, use `--route-exit-code`. With `--exit-code`, `chain-diff` returns 1 for a change in global longest chains. `path-diff` returns 1 only if the selected dependency's shortest route set changed. Invalid arguments, unreadable inputs, existing ZIP or database destinations and malformed lockfiles return 2 with a diagnostic on stderr.

## Query several builds at once

Use a new filename. This command creates one SQLite file containing the four [history tables](docs/reports.md#history-table-exports) and [SQL views](docs/reports.md#sqlite-change-views) for per-build queries and exact changes between builds. The database export and its test suite need Python's `sqlite3` module. The [SQL examples](docs/examples.md#query-a-local-history-database) identify which import brings in each version of `codec`.

```sh
python3 -m lockpaths history examples/before.lock examples/trial.lock examples/after.lock --root app --database builds.sqlite --alias-sources
python3 -m lockpaths verify builds.sqlite --history --list-builds
```

[Reopen a numbered build](docs/examples.md#reopen-one-saved-build) without the original lockfiles. The middle build includes a temporary dependency reached through `preview` and `probe`.

```sh
python3 -m lockpaths why builds.sqlite codec@3.0.0-beta.1 --build 2
python3 -m lockpaths duplicates builds.sqlite --build 3 --explain
```

[Compare any pair](docs/examples.md#compare-two-numbered-builds) by position. Skip the trial build to see the final changes or reverse the selection to trace the paths a rollback would remove.

```sh
python3 -m lockpaths diff builds.sqlite --from-history 1 3 --summary
python3 -m lockpaths path-diff builds.sqlite --from-history 3 1 --target bits --kind lost
python3 -m lockpaths chain-diff builds.sqlite --from-history 1 3 --kind gained
```

[Replay a saved sequence](docs/examples.md#replay-a-saved-timeline) to see exactly when a dependency came and went. Repeat `--build` in the desired order. Omitting it replays every saved build.

```sh
python3 -m lockpaths history builds.sqlite --from-history --build 3 --build 2 --build 3 --routes probe --summary
```

[Save the selected builds](docs/examples.md#save-a-selected-timeline) to a new file for offline review. Lockpaths preserves the original package keys and records each position’s source. It leaves the input database in place.

```sh
python3 -m lockpaths history builds.sqlite --from-history --build 3 --build 2 --build 3 --database rollback.sqlite
python3 -m lockpaths verify rollback.sqlite --history --list-builds --against builds.sqlite
```

With `--against`, Lockpaths checks that the selected graph has every dependency from its source. Supply the immediate input first and [repeat for earlier exports](docs/examples.md#check-a-selection-against-its-sources).

## Scope and limitations

Lockpaths understands package records and references in Cargo.lock formats 1–4, including legacy `[root]` records. It reads the supplied lockfiles, review ZIPs, SQLite histories or its bundled demo examples. It does not contact registries, read credentials, inspect source code or run build scripts. The included fixtures use invented package names and reserved `.invalid` hosts.

A lockfile describes a resolved dependency graph. Platform choices, enabled features and dependency kinds can change which packages are actually compiled. Reports compare recorded identities and edges. [Inline and legacy checksum fields](docs/examples.md#compare-lockfile-formats) are compared as text, with no validation, risk scoring or security decisions. By default, source strings are preserved in JSON and can appear in text. Review private repository names before sharing a report.

## Test and verify

```sh
python3 -m unittest
python3 tools/benchmark.py --packages 2000 --runs 5
python3 tools/smoke_release.py dist/lockpaths-1.69.0.zip --app dist/lockpaths-1.69.0.pyz
```

The smoke test requires the build above. It runs code from a trusted source ZIP in a fresh directory and checks the portable application separately. Append `--wheel dist/lockpaths-1.69.0-py3-none-any.whl` to also test the installed command in a disposable virtual environment. Use `tools/build_release.py --out ANOTHER_DIRECTORY` for a second build. Existing archives are preserved. See [benchmark details and test coverage](docs/verification.md).
