# Verification and measurements

The test suite uses synthetic inputs throughout. Run `python3 -m unittest discover -s tests -v` from the unpacked source.

- Independent enumeration of all direct-edge subsets across 1,571 graph and root combinations checks 1,681 minimum plans, 3,635 shortest target paths and 106 alternative paths. A separate scenario checks a four-edge removal with `simulate`. Deep and wide regressions cover a 1,500-ID route and 2¹¹⁰⁰ minimum plans.
- A separate enumerator checks 930 plain and 930 explained pages including 225 distinct chain cases (90 changed groups, 78 changed links, 43 retained and 14 intact but shorter) with source twins, shifted group numbers, component merges and different heights. A deep regression jumps to the final witness in each of three sets of 2¹⁰⁹⁹ chains.
- The history oracle follows chains across 47 sequences, 181 snapshots and 134 transitions. It checks endpoint and adjacent root matches separately. A five-build, 720-layer test verifies event limits alongside exact continuity and restoration totals.
- Independent maximal-chain enumeration checks 104 build pairs and 620 package positions. These include all six order states, an unambiguous root rename inside a cycle, roots surviving as ordinary dependencies, same-layer rerouting and a one-layer graph. A separate 1,100-layer case verifies three sets of 2¹⁰⁹⁹ chains.
- The order diagram oracle covers 2,092 drawings, 4,560 nodes and 2,806 links. It independently counts qualifying maximal chains, including noncritical targets, exact-source variants and parallel package links. Static SVG checks compare every node and edge with JSON.
- A separate enumeration compares 2,265 pages against sorted chain lists. It includes merged cycles, a focus with six qualifying chains shorter than all 54 global maxima, empty pages and selections crossing a branch boundary. Further regressions cover a 5,000-digit offset and the last chain through a selected group among 2¹¹⁹⁹ ties.
- The independent order oracle enumerates maximal group chains for 2,059 scoped graphs. It covers all directed three-vertex graphs, self-loops, parallel package links, same-version source variants and disconnected components. Further tests check exact counts for 2¹²⁰⁰ ties and a compact summary for a single 2,402-member cyclic group.
- Cross-file verification tests check mismatched source bytes, omitted outgoing links, replacement links with the same total degree and internally consistent changes to filenames, lockfile versions or checksum text. In the chain oracle a five-position history maps into a four-position parent whose own comparison covers every parent build.
- An independent SQLite export oracle matches 147 rows across four selected histories with their corresponding replay tables. It checks ancestor digests, identifier gaps and stored aliases. Additional cases test three generations, narrower roots, repeated positions, conflicting mappings and existing output paths.
- The saved timeline oracle compares eight reports and eight table exports to raw inputs. Regressions exercise one-pass chronological scans, repeated positions, aliased CSV, unavailable route targets, out-of-range overrides and a skipped build with incorrect counts.
- Full history verification sweeps all 512 directed graphs on three vertices in Gray code order, including self-loops. One sequence uses whole graphs and the other changes roots. Both return to the original graph, for 1,026 checked builds. The independent oracle also checks 11 builds and five altered copies that still pass SQLite integrity and foreign key checks.
- The saved-pair oracle checks 48 JSON comparisons and 14 CSV exports against the original lockfiles and database keys. It covers forward, reverse, identical and nonadjacent endpoints, changed roots and aliasing. Separate cases verify limits on outside-scope information and compare graphs with deliberately inaccurate transition totals.
- A SQLite round-trip oracle checks reports from 18 commands with the original lockfiles, including aliased builds, legacy checksums and narrower roots. Regression tests check unchanged bytes, non-ASCII filenames, sidecars, out-of-range selections, overlapping intervals, missing links, mismatched counts and twelve same-version variants.
- A separate enumeration checks 1,309 cycle diagrams, including 335 with no eligible return, for original component membership, directed links, states, exact shortest counts and mandatory annotations. Tests also exercise saved diagrams with source twins and a 640-layer graph. The included SVG is checked against the JSON graph.
- An independent cycle oracle compares minimum hitting sets with exhaustive packing across 1,038 queries, covering 519 anchor and omission cases in both modes. Tests reapply reported cuts to the original graph and verify all 1,201 cut items even when only one cycle is displayed.
- Cycle comparisons are checked against explicit walks across 4,614 graph pairs. These include every single-link toggle on the 512 directed graphs with three vertices, including self-loops. Separate cases cover rooted scope changes, renamed roots, an archived comparison, 3,000 self-loops and a 3,000-package ring.
- A black-box oracle enumerates every simple path on seven seeded graphs and one hand-built cyclic graph. It compares the resulting minimum distances and path sets with 19 command invocations.
- An independent consumer history oracle checks 36 per-consumer records and 27 transition and endpoint comparisons. Cases cover changing entry eligibility, source variants, renamed applications, empty sets and restored ties. A 1,100-layer test checks exact cumulative counts under a two-row limit.
- A forward-walk oracle checks route continuity and actual lost and gained witnesses across 14 snapshots. Regressions cover a missing build target, explicit endpoint changes, a Git pin, different status codes and a 1,150-layer route interruption.
- A paired-endpoint oracle compares 228 pages against forward enumeration. Its graphs include root and target swaps, source variants, cycles, tied routes and endpoint IDs that reappear as ordinary dependencies. CLI tests cover two independently selected Git pins and ZIP replay. A separate layered case preserves 2²⁵⁶ routes while both endpoints change.
- A multi-consumer oracle compares 540 ordered pages against explicit path enumeration across 15 graph pairs. A separate 1,024-layer test checks the final path of each group by calling only the final consumer's iterator.
- An independent forward enumeration checks 35 consumer route pages on a graph with tied paths, cycles, nonlocal packages and scoped entries. Regression tests cover a 4,501-digit offset, an aliased review ZIP and the last route on a 1,200-layer graph. The final page requests only one consumer's path iterator.
- A second oracle checks ten impact queries against independently enumerated paths for a graph with two versions, tied routes, cycles, several consumers and an isolated node.
- Graph regression cases cover a 1,800-package chain, a layered graph with 2⁶⁵ shortest routes, disconnected workspace members and edge-only changes.
- The mandatory-route oracle intersects every simple path in 4,096 directed four-node graphs without self-loops. It checks every witness, including longer routes, plus seeded graphs and a reflexive cycle. A separate 5,000-edge case protects iterative traversal.
- The README and walkthrough example test parses the displayed arguments without invoking a shell and checks them against the CLI and its expected transcript.
- A diff oracle builds independent expectations for 29 synthetic pairs, including package and edge counts, shortest trace paths, changes of source, disconnected packages and consumer links.
- A simulation oracle enumerates every simple route before and after 100 combinations of package and edge exclusions across 33 graphs. It checks incoming links, depths, reachability and witness paths.
- Twelve graph queries check original scope, projected edge state, shortest-route annotations and mandatory components against independent reachability and simple-path enumeration. Static SVG tests compare every node and edge identifier. If Graphviz is available, rendering tests check topology and quoted source labels.
- The source inventory oracle checks 88 detailed and summary reports for source identities and link counts. CLI tests cover aliases on DOT, text and JSON across single and paired inputs.
- An independent Warshall closure table checks 72 workspace reports, including root cycles, mixed direct and transitive roles, source collisions and equal or overlapping version sets. An additional 130-root case exercises large ownership masks.
- Tree tests compare 34 displays with an independent graph oracle, exercise a 2,301-node chain, and check both Unicode and ASCII output at the command entry point.
- A structural oracle verifies weak and strong components, cycle examples, degrees and depths across 54 scoped and whole-file reports. A separate 2,500-package directed cycle tests nonrecursive traversal.
- SQLite acceptance checks compare all 114 exported rows in three databases with the four standalone JSON tables. The event oracle compares 83 event rows and eight version details across a rename, a rollback, checksum changes and same-version source variants. All 256 pairs of two-version, two-source sets exercise version membership boundaries. Additional tests cover a competing writer, dangling links, SQLite companion files, interrupted writes, stdin and a Python build missing `sqlite3`.
- A separate TOML parser and breadth-first traversal check all four history tables. Expanding the interval joins reconstructs 12 original snapshots, 92 selected memberships and 109 links. Test cases include a renamed application, rollback, source and checksum changes, byte-level CSV comparisons, header-only output, repeated graphs and late input failures.
- Event history tests compare 18 scope and filter cases to adjacent standalone comparisons across all eight categories. They check renamed roots, repeated builds, rollbacks and focused histories. Allocation checks limit rendered changes to the requested number and release the parsed graphs.
- A separate lifetime oracle covers every nonempty presence pattern across five snapshots, plus eight combinations of filters and scope. Regression tests check repeated observations, transient links with persistent endpoints, Git revision changes and retention of at most three input graphs.
- A history oracle checks 24 sequences and 92 adjacent comparisons, tracking exact IDs, gaps, returns and counts independently.
- A footprint oracle checks 40 reports on 20 graphs against 115 independent edge removals. Coverage includes 70 direct branches, source twins, cycles through the root and a self-loop. Separate regressions test a 2,400-node chain back to the root and branch-specific witness paths.
- Piped-input tests compare text, DOT and JSON with file-based reports. Cases include both diff positions, a middle snapshot, invalid bytes, BOM and CRLF, isolated carriage returns, Unicode combining marks and duplicate selectors.
- The two-build diagram oracle checks 44 reports for visibility, link membership and omissions across four context settings. CLI tests cover reversing snapshots, renamed roots, unchanged pairs and checksum-only changes.
- A duplicate explanation oracle independently enumerates simple paths for 51 reports. It verifies all first hops and branch overlaps even when the displayed shortest path omits a contributing branch.
- The grouped comparison oracle covers five review pairs and all six relationship states. CLI checks confirm that row limits preserve counts and traces, and that aliases apply to the exact edges shown within each row.
- Markdown checks compare generated review notes with `docs/review.md` and verify limited, summary and traced comparisons. When the local `pandoc` command is available, tests parse seven tables and round-trip unusual cell contents through its GitHub-flavored Markdown reader. The workspace review adds five tables and includes separate assertions for missing roots and empty trace results. Pandoc is optional.
- The branch comparison oracle checks 21 synthetic pairs using simple paths. It covers ambiguity after exact matching, source switches, root reentry and all six outcomes. CLI assertions include independent trace budgets and empty dependency sets.
- A route-set oracle enumerates simple paths on 27 paired graphs and verifies all eight states and the first lost and gained paths. A layered fixture compares 2⁵¹² shortest paths per snapshot, half shared.
- Change impact is checked by exhaustive simple paths in 25 pairs with and without selected roots. The CLI suite includes a 2,600-node chain and a root switch within an unchanged cycle.
- An independent per-application traversal checks 28 workspace comparisons, including isolated root changes and exact source twins. An additional 130-application case checks wide masks and shared cycles.
- Export checks join CSV and JSON rows on a hand-numbered nine-ID graph. Sixteen CLI invocations cover aliasing, rooted and whole-file scopes, package rows and edge rows. Separate tests check UTF-8 under an ASCII terminal and exact CRLF output.
- Two-build export tests reverse the pair and reconstruct each graph with shared numeric IDs. Regressions include distance-only changes below a shortcut, checksum-only changes, root remapping and unchanged selections with edits elsewhere.
- An independent path enumerator checks 77 first-hop reports, including 56 branch selections, 19 unreachable branches and 17 paths longer than the global minimum. A separate CLI case selects the last of 2²³⁹ shortest paths through one first hop.
- An alternatives oracle compares 266 path reports with independently enumerated simple paths. For every four-node digraph without self-loops, a separate test checks full, limited and hop-bounded paths for all 3,072 reachable cases. A 5,200-node chain with back edges checks cycle handling.
- A disjoint path oracle independently enumerates simple routes and minimum hitting sets in 314 edge and package comparisons. Regressions replay cuts with `why`, reroute a unique shortest path, preserve opposite arcs, and check a chain with 4,200 intermediate packages and 1,200 parallel branches in separate graphs.
- A dominator oracle removes one package at a time and recomputes reachability. It checks 555 reports including 40 focused cases. Additional tests compare ancestors and losses with `why --mandatory` and `simulate --avoid` and traverse a chain with 6,500 dependencies.
- Edge-removal tests cover 560 reports and 2,806 independent link omissions, including all 512 directed three-node graphs with possible self-loops. CLI checks compare the root's outgoing links with direct branch footprints. A 4,100-package cycle exercises a return link to the root.
- Independent exclusion walks across 31 snapshot pairs check 246 candidate outcomes and 199 affected-ID examples. Tests cover equal-size swaps, missing candidates, remapped roots, source variants, cycles and nested subtrees with 5,200 changed candidates.
- An independent bridge oracle tests 31 build pairs by removing every scoped link. It checks 162 candidates in all eight states and 250 traced effects. Separate cases verify shortest bypasses in both directions, a 4,100-link chain and a display cap of two searches for 42 changed links.
- Bundle checks compare JSON, CSV and DOT members byte-for-byte with standalone commands, rejoin both graph snapshots, verify every file digest and test renamed roots. Further cases cover different output paths and hash seeds, a competing writer, a dangling symlink and a simulated late write failure.
- A reconstruction oracle compares 80 saved graphs, 908 package records and 1,634 directed links with independently traversed input scopes. Negative cases include altered roles, distances, checksums, endpoints, trace paths and root metadata, even when the changed files have updated manifest digests.
- An exhaustive path oracle checks 1,284 pages across 34 small graph pairs. It handles cycles, swapped roots and same-version source twins. CLI checks sample last pages among 2^511 possibilities per group, and a separate test traverses a chain of 4,200 links.
- An independent overlap oracle checks 42 graph pairs against per-branch traversals. Acceptance cases include partial source moves, branch upgrades, unpaired variants, separately limited witnesses, one million changed pairs and reuse of the first-hop indexes across reports.
- Saved comparison tests match CLI reports to their original inputs, including all detailed diff views, selected root pairs, whole workspaces and both CSV tables. Separate fixtures exercise outside-scope evidence, trace-only sources and ordering across twelve aliases.
- Saved snapshot acceptance tests compare all single-graph commands against their original inputs. They independently remap export keys, compare both sides, and cover legacy roots, narrowed graphs, preserved aliases, raw CSV and DOT, and ZIP input on stdin.
- Parser tests include local and registry twins, pinned Git sources, build metadata, legacy records, malformed inputs and ambiguous references.
- Demo checks compare all four report bodies with ordinary CLI invocations, verify all embedded lockfile bytes, and pipe a portable example into another command. The sample list is explicit in `lockpaths/samples.py`.
- CLI cases check JSON, readable output, return statuses, error channels, path limits and explicit roots. Distribution tests build twice and compare bytes, then run the zipapp in an isolated interpreter.

## Release artifacts

`tools/build_release.py` produces a source ZIP, portable `.pyz` and `py3-none-any` wheel. It sorts entries, fixes timestamps and file modes, and creates new files exclusively. Rebuilding the same input with the same compression library should give identical bytes. The package only asks for Python 3.11 or later and has no external runtime dependencies.

The distribution tests build twice in different temporary paths, compare archives, verify the wheel manifest and every recorded byte length and digest, and check the package files against the portable application. The local [installation check](examples.md#install-the-optional-wheel) tests all commands through the generated console script. It also verifies that the imported module lives in the test virtual environment and compares output streams with the zipapp for success, changed and invalid inputs. Python installations without `ensurepip` can still run the normal suite and the two other smoke checks.

## End-to-end timing

```sh
python3 tools/benchmark.py --packages 2000 --runs 5
```

The generator builds a binary tree with cross-edges, containing 2,000 packages and 2,998 edges. Every node is reachable. In the second snapshot every 103rd package starting at index 1 changes patch version.

These Lockpaths 1.11 measurements used CPython 3.12.16 on a shared Linux x86-64 worker. Each sample starts a new `python3 -B -S -m lockpaths` process, reads the lockfiles, generates JSON and captures stdout through process exit. Each command gets one unmeasured warm-up and five timed runs. Fixture generation and parsing captured JSON in the harness occur outside the timer.

The `roots` workload uses the whole file. `workspace` compares `crate-1` and `crate-2`. Other workloads select `app`. Target queries use the last package. `simulate` excludes `crate-1`. `history` compares the original, changed and original builds in sequence. `footprint`, `simulate`, `workspace`, `sources` and `history` use `--summary`. The remaining commands use their default display limits.

| Command | Median | Minimum | Maximum | Output bytes |
| --- | ---: | ---: | ---: | ---: |
| `roots` | 136.5 ms | 134.4 ms | 212.2 ms | 299 |
| `stats` | 139.3 ms | 130.4 ms | 161.1 ms | 4,032 |
| `deps` | 202.7 ms | 139.0 ms | 331.8 ms | 285,341 |
| `footprint` | 134.5 ms | 120.0 ms | 187.8 ms | 4,449 |
| `tree` | 145.0 ms | 136.8 ms | 153.0 ms | 774,189 |
| `why` | 131.4 ms | 116.7 ms | 296.0 ms | 28,708 |
| `impact` | 121.6 ms | 111.1 ms | 125.9 ms | 7,151 |
| `simulate` | 123.2 ms | 119.9 ms | 127.7 ms | 760 |
| `graph` | 145.6 ms | 117.5 ms | 172.7 ms | 9,971 |
| `workspace` | 121.8 ms | 121.1 ms | 129.2 ms | 694 |
| `sources` | 119.0 ms | 114.9 ms | 334.7 ms | 967 |
| `duplicates` | 129.4 ms | 119.8 ms | 140.2 ms | 202 |
| `diff` | 179.6 ms | 172.6 ms | 193.6 ms | 41,977 |
| `history` | 257.6 ms | 255.1 ms | 261.8 ms | 1,864 |

The new `graph-diff` workload in 1.13 used the same setup. Its median was 208.9 ms across five timed runs (188.9–358.1 ms, 47,196 output bytes).

Run a subset with `--command deps --command diff` or add `--json` to see each timing. Supply `--app PATH_TO_PYZ` to measure the portable command from an isolated temporary directory. Timings vary with host contention, Python version, input shape and output volume. The synthetic workload and flags are defined in `tools/benchmark.py`.

## Portable application sample

In version 1.15, the same generated graph and five timed runs per command used `--app` to launch the zipapp from an isolated temporary directory. The host was a shared Linux x86-64 worker running Python 3.12.16.

| Workload | Median | Minimum | Maximum |
| --- | ---: | ---: | ---: |
| `duplicates` | 178.1 ms | 148.5 ms | 198.5 ms |
| `footprint` | 201.5 ms | 175.9 ms | 476.9 ms |
| `diff` | 293.4 ms | 224.8 ms | 313.9 ms |
| `history` | 351.2 ms | 308.9 ms | 453.7 ms |

The source measurements above and this portable sample were taken separately on shared infrastructure. Compare release performance using the same machine, inputs and command options in a single session.

## Timing minimum direct link covers

```sh
python3 tools/benchmark_cover.py --groups 1024 --runs 5
```

The synthetic graph contains 2,052 packages and 5,126 links. There are 2¹⁰²⁴ minimum plans. The benchmark checks the minimum of 1,025 links, the exact plan count, the three branch counts and the shortest selected path to `tile`. Five new Python 3.12.16 processes after warm-up on shared Linux x86-64 took a median **413.3 ms**, ranging from 264.2 to 848.2 ms. Each wrote 1,162 bytes of JSON. Times include startup and parsing.

## Timing reverse route pages

```sh
python3 tools/benchmark_paths.py --layers 256 --impact --runs 5
```

This graph has 514 packages and 1,024 dependency links. It gives the application 2²⁵⁶ shortest routes to `sink`. Counting paths from all 513 consumers gives 3 × 2²⁵⁶ − 2. After one warm-up per page, five fresh Python 3.12.16 processes on the shared Linux x86-64 worker had median times of 297.6 ms (202.0–456.2 ms) for the first path and 328.3 ms (269.0–450.1 ms) for the last. The tool checks the exact counts, offsets and every returned ID.

## Timing cycle pages

```sh
python3 tools/benchmark_paths.py --cycle --layers 256 --runs 5
```

A return link closes all 2²⁵⁶ routes in the layered graph, giving 514 package IDs and 1,025 directed edges. Each call selects one page of size one and computes mandatory links. The checker verifies every returned ID and the common link from `sink` to `app`. On Linux x86-64 with Python 3.12.16 the source command took **384.8 ms** for the first page and **307.9 ms** for the last, medians over five runs per page after warm-up. These timings include startup and vary with host load.

An independent oracle covers 1,284 cycle pages, including the 512 directed graphs on three vertices, optional self-loops, source variants, cuts, first hops and longer detours. A separate test selects the final return through 1,100 layers and verifies its mandatory package.

## Timing the final shortest path

```sh
python3 tools/benchmark_paths.py --layers 256 --runs 5
```

The version 1.19 benchmark creates 514 packages and 1,024 edges with 2²⁵⁶ shortest paths from `app` to `sink`. It pipes the generated snapshot to fresh CPython 3.12.16 processes on the shared Linux x86-64 worker and requests one JSON path per invocation. Each page gets a warm-up and five timed runs. The timer includes launch, input and output transfer, parsing, computation and process exit. The harness checks the exact count, offset and every package on each path outside the timer.

| Page | Median | Minimum | Maximum |
| --- | ---: | ---: | ---: |
| First | 100.8 ms | 87.7 ms | 132.7 ms |
| Last | 104.5 ms | 96.8 ms | 138.2 ms |

Independent path enumeration checks 243 pages, including empty pages, cycles and exclusions. Separate CLI tests seek to the last two paths in a 2⁵¹²-route graph and round-trip an offset containing 4,817 digits. The test suite never generates all routes in those large examples.

## Workspace comparison timing

```sh
python3 tools/benchmark.py --command workspace-diff --packages 2000 --runs 5 --json
```

On the shared Linux x86-64 worker, Lockpaths 1.23 with CPython 3.12.16 compared two 2,000-package snapshots with 2,998 edges each. It selected `crate-1` and `crate-2` and requested a JSON summary. After one warm-up, five fresh source CLI processes took 313.6, 286.1, 676.8, 306.2 and 278.1 ms. The median was 306.2 ms, with 1,797 output bytes in each run.

## Longer route timing

```sh
python3 tools/benchmark_alternatives.py --limit 100 --runs 5
python3 tools/benchmark_alternatives.py --limit 1000 --runs 5
```

This Lockpaths 1.29 workload uses a complete directed graph with 12 packages, 132 edges and 9,864,101 simple routes from `app` to `sink`. Each route chooses an ordered subset of ten intermediate IDs. The harness verifies the first K routes against permutations after timing. Use `--emit` to inspect the synthetic input or `--app PATH_TO_PYZ` to run the portable application.

Five fresh source CLI processes per limit, after one warm-up each, produced the following results under CPython 3.12.16 on a shared Linux x86-64 worker. Timings include startup, piped input, graph construction, search, JSON output and process exit.

| Limit | Median | Range | Output bytes |
| ---: | ---: | ---: | ---: |
| 100 | 111.4 ms | 91.7–153.0 ms | 38,651 |
| 1,000 | 166.2 ms | 132.3–312.4 ms | 487,561 |

## Timing two-build removal comparisons

```sh
python3 tools/benchmark_dominators.py --length 5000 --runs 5
python3 tools/benchmark_dominators.py --length 10000 --runs 3
```

In a chain of length n, the root's separate leaf trades places with the leaf at the far end. Every intermediate's loss set changes while its size stays fixed. This produces n(n+1)/2 removal relationships on each side. The benchmark checks the count of changed candidates, the displayed intersection sizes and the exact pair of swapped leaf IDs.

A shared Linux x86-64 worker running CPython 3.12.16 produced the following source-command measurements. They include process startup, parsing both files, computing the comparison, tracing `p1`, writing JSON with `--limit 2` and exiting. The first warm-up run is excluded. Worker load can vary.

| Packages per file | Relationships per file | Runs | Median | Range |
| ---: | ---: | ---: | ---: | ---: |
| 5,003 | 12,502,500 | 5 | 1,785.9 ms | 1,162.8–1,862.3 ms |
| 10,003 | 50,005,000 | 3 | 3,245.2 ms | 3,091.4–3,283.9 ms |

## Timing a complete review ZIP

```sh
python3 tools/benchmark.py --packages 2000 --runs 5 --command bundle
```

A 2,000-package, 2,998-edge synthetic pair produced a 31,913-byte ZIP. Five fresh source CLI processes after warm-up had a median of 900.5 ms and ranged from 570.7 to 1,519.7 ms on a shared Linux x86-64 worker with CPython 3.12.16. This includes input, full comparison tables, rooted review views, one trace, source aliasing, compression and creation of a new file. The timing tool checks each receipt against the ZIP and verifies identical archive bytes across repetitions. For this command it reports the ZIP size.

## Timing link histories

```sh
python3 tools/benchmark_history.py --branches 1000 --cycles 8 --runs 3
```

All 1,002 packages remain in every build. The command runs 17 snapshots through the CLI. Each of 1,000 branches drops a link to the shared package eight times and restores it eight times. The benchmark checks the rollback, all 8,000 removals and 8,000 additions, and a complete sequence of nine spans for a displayed link.

On the shared Linux x86-64 worker with CPython 3.12.16, three fresh CLI processes after warm-up had a median time of 873.7 ms and a range of 688.7–1032.7 ms.

To measure event reporting on the same history, run `python3 tools/benchmark_history.py --events --branches 1000 --cycles 8 --runs 3`. This counts 16,000 link events and returns the first three rows. A separate run on the shared worker measured a median 2,345.2 ms (range 1,364.4–2,761.4 ms). Shared worker load varies between runs.

## Timing cycle history

```sh
python3 tools/benchmark_history.py --cycle-history --branches 1000 --cycles 8 --runs 3
```

This synthetic series alternates one large cyclic group with an acyclic graph. The application always reaches all 1,002 IDs. The shared package points to every branch. In the middle build of each pair, all 1,000 branches drop the link back. The verifier checks 8,000 removed links and 8,000 surviving links that cease to be cyclic, their restoration, formation and dissolution counts, and exact intervals. A source run on Linux x86-64 with Python 3.12.16 took a median **1,692.7 ms** for 17 builds, ranging from 1,652.4 to 1,803.3 ms. The timer includes process startup after one excluded warm-up. The JSON assertions run after the timer.

An independent walk checks 24 combinations of graph series, name filters and summary output, including same-version source variants and collisions between selected roots. Regression tests also count component passes and compare cyclic intervals with ordinary link presence.

## Timing dependency order

```sh
python3 tools/benchmark_paths.py --order --layers 1000 --runs 5
```

For 2,002 synthetic packages, 4,000 links and 2¹⁰⁰⁰ tied longest chains, the source command took a median 441.0 ms (range 381.8–564.2 ms) over five fresh Python 3.12.16 processes after warm-up on Linux x86-64. The benchmark checks the exact count, mandatory groups, number of layers and the selected package’s participation in half the chains. The JSON summary occupied 1,709 bytes.

```sh
python3 tools/benchmark_paths.py --order-pages --layers 1000 --runs 5
```

On the same synthetic graph, the last page of one chain took **1,241.5 ms** globally and **1,205.7 ms** through `a500`. These medians include interpreter startup and JSON output for the 1,002 groups. The benchmark verifies every group in order, the exact offset and the end of the selection. The measurements used five fresh Python 3.12.16 processes after warm-up on a shared Linux x86-64 machine. Other simultaneous workloads affect the figures.

```sh
python3 tools/benchmark_paths.py --order-diagram --layers 256 --runs 5
```

The diagram benchmark checks the 513 groups remaining after restricting 514 packages to the longest chains through `a128`. It verifies all 1,020 links and the three groups on every selected chain. The source command took a median of **581.0 ms** (range 522.3–896.4 ms) over five fresh Python 3.12.16 processes after warm-up on shared Linux x86-64. The JSON occupied 493,117 bytes.

```sh
python3 tools/benchmark_paths.py --order-diff --layers 1000 --runs 5
```

The second lockfile replaces one group halfway through a 2,002-package graph. Each build has 2¹⁰⁰⁰ longest chains. Exactly 2⁹⁹⁹ are retained, 2⁹⁹⁹ lost and 2⁹⁹⁹ gained. Five fresh source runs after warm-up measured **1,847.7 ms** median (range 1,234.3–2,174.7 ms) on shared Linux x86-64 with Python 3.12.16. Limiting the changed positions to a single row kept JSON to 4,097 bytes.

```sh
python3 tools/benchmark_paths.py --order-history --layers 256 --runs 5
```

Nine alternating snapshots of 514 packages each contain 2²⁵⁶ longest chains. The benchmark checks all eight changes and an exact split of 2²⁵⁵ continuous and 2²⁵⁵ restored chains. JSON summary output occupied 16,306 bytes. Five fresh Python 3.12.16 processes after warm-up on shared Linux x86-64 took **1,631.7 ms** median (range 1,259.3–1,689.9 ms).

```sh
python3 tools/benchmark_paths.py --chain-diff --layers 257 --runs 5
```

Each 516-package build contains 2²⁵⁷ longest chains. The benchmark selects the last of 2²⁵⁶ lost, retained and gained chains and checks all 259 groups of each witness. Five fresh processes per selection after warm-up on shared Linux x86-64 with Python 3.12.16 took **726.3 ms** for lost chains, **588.2 ms** for retained chains and **933.6 ms** for gained chains, all medians. The timing includes JSON output and process startup.

```sh
python3 tools/benchmark_paths.py --explain --layers 257 --runs 5
```

For the same two graphs, this run checks the explanation of the final witness in each set. Lost and gained witnesses name one unmatched group and retained chains match in full. Across five fresh processes per set after warm-up, the median times were **456.7 ms** for lost, **876.8 ms** for retained and **858.0 ms** for gained chains. Shared Linux x86-64, Python 3.12.16. Host load varies between runs.

## Timing saved history queries

```sh
python3 tools/benchmark_history.py --saved --branches 1000 --cycles 8 --runs 5
```

The benchmark writes one 17-build database before starting the timers. The 1,002 packages remain present while 1,000 links disappear and return eight times. Each query runs in a fresh process with one untimed warm-up. The benchmark checks the answer after timing each process.

| Query | Median | Range |
| --- | ---: | ---: |
| Verify the entire history | 455.4 ms | 375.8–504.5 ms |
| Summarize the final graph with `stats` | 478.2 ms | 339.1–559.9 ms |
| Compare the first two builds | 640.5 ms | 355.0–701.7 ms |
| Compare the matching endpoints | 458.8 ms | 281.4–811.6 ms |

These five-run samples used the source command on the shared Linux x86-64 worker with Python 3.12.16. This 1.58 export occupied 593,920 bytes before 1.60 added two source mapping tables. The same fixture used 446,464 bytes without the two interval-start indexes. On this worker the indexed scans avoided SQLite's temporary sorts. File size and runtime vary with SQLite version and worker load.

The `--saved` benchmark also checks a four-position sequence against the complete 17-build source using `verify --history --against`. With version 1.61 and the same workload, the comparison took a median 1,277.5 ms across five fresh Python 3.12.16 processes, ranging from 1,082.6 to 1,664.5 ms. This includes verifying both databases, reading the parent file for its digest and checking the exact selected dependencies. The 1.61 parent file occupied 602,112 bytes.

## Timing SQLite export and change queries

```sh
python3 tools/benchmark_history.py --database --branches 1000 --cycles 8 --runs 5
```

Before the two interval-start indexes were added, on the same 17-build fixture, five fresh Python 3.12.16 CLI processes after warm-up measured a median 1,813.1 ms (range 1,323.3–2,257.1 ms) to create the database on the shared Linux x86-64 worker. This includes input parsing, comparisons, indexing, integrity checks and the file digest. Each file occupied 446,464 bytes. The benchmark checks all four table sizes and the rollback flag.

A separate timer, after opening each database read-only, measured a median 10.6 ms (range 4.6–16.8 ms) to group the 16,000 events by kind. The tool checks both groups of 8,000. These timings depend on worker load and SQLite version.

## Timing branch overlaps

```sh
python3 tools/benchmark_coexistence.py --branches 1200 --names 1200 --runs 3
```

Each direct branch reaches a shared hub. The new hub starts reaching a second version of each name. This produces 1,440,000 changed branch and name pairs. The CLI returns all totals and the first three rows. Across three fresh CPython 3.12.16 processes after warm-up, the median was 989.7 ms with a range of 879.8–1053.9 ms on the shared Linux x86-64 worker.

## Timing a selected route change

```sh
python3 tools/benchmark_paths.py --compare --layers 256 --runs 3
```

This changes one of the two package IDs in the middle layer. Each snapshot has 514 packages, 1,024 edges and 2^256 shortest paths to `sink`. Each of the three groups has 2^255 paths. The benchmark checks the exact counts, final offset, full expected path and end-of-page marker for every fresh CLI invocation.

On the shared Linux x86-64 worker with CPython 3.12.16, median times after warm-up were 418.9 ms for the last lost path, 401.3 ms for the last retained path and 414.5 ms for the last gained path. The three-run ranges were 392.0–448.3 ms, 239.3–425.8 ms and 268.2–466.2 ms. Timings include interpreter startup, both parses, computation and JSON output.

## Timing reverse route comparisons

```sh
python3 tools/benchmark_paths.py --consumer-diff --layers 256 --runs 5
```

The test replaces one middle node in a graph with 513 consumers of a shared target. It checks the exact route totals, final offset and every package on the last lost, retained and gained paths. Five fresh processes after one warm-up per group on the shared Linux x86-64 worker with Python 3.12.16 measured medians of 421.6 ms for the last lost route, 442.5 ms for the last retained route and 367.5 ms for the last gained route.

## Timing shortest route history

```sh
python3 tools/benchmark_paths.py --history --layers 256 --runs 5
```

Each of nine builds has 2²⁵⁶ shortest paths. Alternate snapshots replace one middle ID. The benchmark checks eight transitions, the first-to-last comparison and witnesses for the two halves of the original path set. One half stays present throughout the sequence and the other half returns. On the shared Linux x86-64 worker, five fresh Python 3.12.16 processes after warm-up had a median of 369.1 ms (range 327.0–673.1 ms).

## Timing consumer histories

```sh
python3 tools/benchmark_paths.py --consumer-history --layers 256 --runs 5
```

This extends the nine-build benchmark to every consumer. Each build has 513 consumers, with 514 distinct starting IDs over the entire series. The tool checks all eight transitions, first-to-last counts, continuous and restored paths, per-consumer totals and the two-row display limit. Five fresh Python 3.12.16 processes after warm-up on the shared Linux x86-64 worker had a median of 462.2 ms (range 447.0–740.9 ms).

## Timing saved review verification

```sh
python3 tools/benchmark.py --packages 2000 --runs 3 --command verify
```

The command generates the review ZIP before timing begins. For two files of 2,000 packages and 2,998 edges each, verification took a median 687.6 ms across three fresh CPython 3.12.16 CLI runs after warm-up, ranging from 547.0 to 705.3 ms on a shared Linux x86-64 worker.
