# Changes

## 1.69.0

- Use `cover` to identify required, interchangeable and already covered direct links. Get an exact count of minimum selections preserving all reachable package IDs and inspect one selection.
- Trace any reachable package under the selected links. For a direct edge see how many minimum selections use it, plus an alternative path for an interchangeable selected link.
- Try `cover.lock` with a return to the root and two independent pairs. The same report works on saved review snapshots and SQLite builds.

## 1.68.0

- Use `chain-diff --explain` to tell which groups or links changed, or see how far an intact sequence now falls below the maximum. Inspect missing package IDs and surviving members of split or merged groups.
- Try `layers-extended.lock` to see two chains lose longest status after one new prerequisite appears. The explanation works with pagination, saved inputs, source aliases and all three output formats.

## 1.67.0

- Page through the actual longest chains lost, retained or gained between builds using `chain-diff`. Find equivalent group IDs on either side and export the result as text, JSON or Markdown.
- Use two files, an archived review or two numbered builds. The optional exit status reflects changes to longest chains across the entire selection.

## 1.66.0

- Use `history --order` to track longest chains across a release sequence or rollback. Count uninterrupted and restored chains separately. Inspect package-level events even when earliest layers stay the same.
- Filter events by package name and reuse saved SQLite build selections. Use `--order-exit-code` to detect changes at any adjacent step.

## 1.65.0

- Compare dependency positions and exact longest-chain sets with `diff --order`. Trace how many global chains a package lost, retained or gained even when its position stayed the same.
- Use `--order-exit-code` to distinguish order changes from other graph edits. Read the comparison as terminal text, JSON or Markdown from two lockfiles or a saved pair.
- Keep selected roots, targets and ambiguous sources visible in compact order diagrams.

## 1.64.0

- Draw dependency-first group diagrams with `order --diagram`. Label the original package links crossing each group boundary and count the selected chains using that link.
- Highlight the longest chains through a target, including targets with slack. Use `--hide-context` to omit everything outside those chains.

## 1.63.0

- Use `order --chains` to page through the longest dependency chains globally or through one selected package. Jump to an exact decimal offset and look up all members of the displayed groups.
- Show filter counts and mark full-scope targets in layer reports. Preserve actionable option errors when aliasing source names.

## 1.62.0

- Build just the selected command’s argument parser on startup. Keep the full command list for top-level help and unknown commands.
- Show dependency-first layers with `order`. Keep cyclic packages together and count distinct longest chains of groups. Identify the groups present on every longest chain.
- Explain a selected package’s earliest and latest layer, slack and best chain through its group. Use full-graph, rooted, review ZIP or SQLite inputs.

## 1.61.0

- Compare a saved selection with its source database using `verify CHILD --history --against PARENT`. Repeat `--against` to check earlier generations. Each comparison checks exact source bytes, position mappings, package IDs, aliases, checksum text and the complete directed graph reachable from each chosen root.
- Report the number of verified generations separately from the number recorded. A partial chain can be checked without the earliest file.

## 1.60.0

- Save selected SQLite timelines as new, standalone histories. Narrow individual roots, reorder builds and preserve existing aliases and sparse database keys.
- Record the source digest and position mappings through repeated exports. Inspect each generation with `verify FILE --history --list-builds`. Original exports from 1.44 onward can serve as input.

## 1.59.0

- Replay a complete database with `history FILE --from-history`. Repeat `--build` for any ordered selection. Trace temporary changes across a rollback, calculate the selected intervals and retain original package keys.
- Reuse the interval scan for complete histories. Apply root and target overrides by position even when the same build appears twice.

## 1.58.0

- Check a complete saved history with `verify FILE --history`. Add `--list-builds` for numbers, filenames, roots and graph sizes. Recompute all transitions, membership roles, package lifetimes and rollback flags.
- Scan both interval tables in start order with two new indexes. Continue reading original 1.44 exports and subsequent version 1 databases.

## 1.57.0

- Compare any two saved SQLite builds with `--from-history A B`. Run a dependency, route, workspace or diagram comparison and export changes with the original database IDs.
- Distinguish missing evidence in an application-only capture from a package known to be absent or outside the query. Label ordered endpoints in text, diagrams and Markdown.

## 1.56.0

- Reopen any numbered build in a closed SQLite history with `--build N` on all 16 single-graph commands. Use the saved root or select a narrower scope. Keep the original cross-build keys when exporting CSV or JSON.
- Check the selected graph against recorded membership, count and distance information. Recover sparse IDs, source aliases and interval gaps from earlier version 1 databases.

## 1.55.0

- Draw cycles through a specific dependency with `cycle --diagram`. Keep the original group visible after a first-hop selection or omissions. Distinguish a missing outward route from a missing return.
- Include exact shortest counts per node and link in JSON. Mark links required on longer cycles too, and label the share of shortest cycles on smaller diagrams.
- Add a self-contained SVG example and check its node and link IDs against the CLI graph.

## 1.54.0

- Find independent cycles with `cycle --disjoint edges` or `cycle --disjoint packages`. Both report a minimum cut that removes every cycle through the selected package while retaining the package itself.
- Keep self-loops visible in package cuts. Apply omissions before calculating the additional cut, and use `--limit all` to inspect all independent cycles.

## 1.53.0

- Explain the cycles that pass through a particular package with `cycle FILE PACKAGE`. Count and page shortest cycles or show longer alternatives. Check each first hop and restrict to one branch.
- Identify mandatory links across all eligible cycles, then test a package or link omission in memory. Self-loops count as one-link cycles.

## 1.52.0

- Track cyclic groups across multiple builds with `history --cycles`. See when a surviving link loses its return path, when it becomes cyclic again and whether the first and final snapshots agree.
- Follow renamed applications for step comparisons while retaining the exact package IDs in the interval tables. `--cycle-exit-code` checks all adjacent steps.

## 1.51.0

- Compare cyclic groups with `diff --cycles`. Separate changed links from existing links that gain or lose a return path. Follow formations, splits, merges, rewiring and self-loops.
- Use `--trace` to inspect a shortest cycle through a named package and `--cycle-exit-code` to check all cyclic links in scope. Text, Markdown, JSON and saved review ZIPs use the same comparisons.

## 1.50.0

- Track the shortest routes of every eligible consumer across many builds with `history --routes TARGET --consumers MODE`. Compare whole workspaces or selected applications.
- Separate consumers reaching the target in every snapshot from those keeping a continuous shortest route. Show cumulative changes and restored routes per consumer.
- Clarify the empty-baseline case when matching routes appear only in intermediate snapshots. Exclude the selected root from single-root history targets and avoid suggesting out-of-scope IDs for paired comparisons.

## 1.49.0

- Trace one dependency through a sequence of builds with `history --routes`. Measure how many shortest routes survive every build and how many disappear and return.
- Pair a different target in a specific snapshot with `--target-at`. Use `--route-exit-code` to check for route changes independently of other graph changes.

## 1.48.0

- Use `path-diff --after-target` to compare routes across a version upgrade, package rename or source change. Pair just the two terminal IDs and the selected applications. Preserve all intermediate IDs.
- Separate the exact target identity change from route changes in JSON and exit status. Use the same rule when comparing many consumers.

## 1.47.0

- Compare routes from all consumers, local consumers or entry packages with `path-diff --consumers`. Use two lockfiles or a saved review ZIP. Inspect exact route counts, per-consumer changes and paged paths in text, Markdown or JSON.
- Pair selected roots even across a rename while preserving exact identities for intermediate packages.

## 1.46.0

- Page all tied shortest routes across consumers with `impact --routes` or repeated `--consumer` options. Restrict the starting points to entries, local packages, all consumers or selected exact IDs.
- Jump to a consumer's first route with its offset. Use `--paths-only` to keep individual consumer rows out of large reports.

## 1.45.0

- Query package, edge, version and root changes in SQLite with dedicated views and a unified event stream. Compare an entire sequence without storing a row for every unchanged link at every step.
- Check database destination names before reading piped input and reject names that conflict with another database's companion files.

## 1.44.0

- Write all four history tables to one new SQLite file. Query snapshots through `package_history` and `edge_history`. Check interval counts, foreign keys and database integrity before publishing the file.

## 1.43.0

- Export an ordered sequence as four joinable CSV or JSON tables. Share numeric package keys across snapshots and use compact membership and link intervals.
- Accept history flags between file paths. Guard two-value options against accidentally consuming another option. Show changes to the selected root even if all package and link counts stay fixed.

## 1.42.0

- Follow an application through a rename with `history --root-at INDEX SELECTOR`. Set a default root or choose each snapshot's root independently.
- List exact package, link, version, role, checksum and root changes in order with `--events`. Focus on names, limit rows or request totals only.

## 1.41.0

- Show the exact build intervals during which each package or dependency link was present with `history --lifetimes`. Filter by one or more package names and preserve both incoming and outgoing links.
- Distinguish interruptions, intermediate-only records, introductions, retirements and continuous presence. Keep counts complete when limiting output.

## 1.40.0

- Add `diff --coexistence` to show where multiple versions or same-version source variants start or stop sharing a direct dependency branch. Trace exact paths, including routes longer than the overall shortest path.
- Include the comparison in rooted review bundles and preserve access to earlier review ZIPs. Reuse the branch alignment and reachability masks when creating a review.
- Report out-of-scope `path-diff` targets without suggesting unusable IDs.

## 1.39.0

- Add `path-diff` for paging lost, retained and gained shortest routes to one exact dependency. Read two lockfiles or a saved comparison, and use text, JSON or Markdown.
- Count each route set exactly, skip directly to large offsets and optionally return status 1 for route changes to the chosen dependency.

## 1.38.0

- Recompute any two-build view from a saved ZIP with `--from-bundle`. Select a narrower pair, change the trace or export filtered tables with their original join keys.
- Preserve known packages outside each saved graph and the original ordering of aliased versions. Flag traces missing context outside the stored selection.

## 1.37.0

- Query a review ZIP directly with `--snapshot before` or `--snapshot after` on 15 single-graph commands. Validate its tables and traces before answering.
- Preserve source aliases, the selected root and numeric export keys. Allow narrower queries on saved dependencies and keep selection metadata in JSON.

## 1.36.0

- Add `verify` for saved review ZIPs. Check all six report digests and reconstruct the two graphs to validate link membership, package metadata, ordinary changes and in-scope traces.
- Keep the original Cargo format and preferred root in new manifests. Accept 1.35 reports with missing format metadata.
- Preserve exact source twins and original traversal ranks, including non-contiguous table IDs and double-digit aliases.

## 1.35.0

- Create an offline review ZIP with `bundle BEFORE AFTER --output FILE`. Collect a combined Markdown review, full JSON diff, two joinable CSV tables, a DOT graph, a reading guide and a manifest.
- Print a receipt for the completed archive. Keep the source labels consistent across reports and protect existing destinations, including concurrent file creation.
- Reuse the comparison and dominator indexes across reports. Verify each export against its standalone CLI and time the complete archive from synthetic inputs.

## 1.34.0

- Compare reachability bridges between two builds with `diff --bridges --root ROOT`. Track links that become necessary, gain bypasses, or change their exact loss sets.
- Follow either endpoint with `--trace` to see the affected IDs and one shortest surviving route on the side with a bypass. Limit bypass searches independently of the link and effect tables.

## 1.33.0

- Compare single-package loss sets across builds with `diff --dominators --root ROOT`. Detect equal-size swaps, distinguish dependency membership changes from rerouting and match exact package identities.
- Trace affected IDs, export Markdown or JSON and cap examples separately from change rows. Add a benchmark for nested loss sets that would be quadratic to materialize.

## 1.32.0

- Rank every single-link removal with `dominators --edges`. Detect whether a dependency can still be entered when its other incoming links come from within a cycle.
- Inspect one link with `--edge FROM TO`. List the full set disconnected or show the shortest surviving route with before and after depths.

## 1.31.0

- Rank every dependency by the number of other IDs that would lose reachability if it were removed. `dominators` computes all counts from a single tree.
- Focus on one dependency with `--target` to see its unavoidable ancestors and all IDs it alone keeps reachable. Ranking limits leave this detail intact.

## 1.30.0

- Find a maximum set of paths that share no edges or intermediate packages with `disjoint`. Report a matching minimum cut that callers can replay using `why` exclusions.
- Show the direct-link exception in package mode, explain when the shortest path is absent and distinguish a disconnected target from one outside the original scope.
- Keep counts and cuts complete when limiting displayed routes. Include a synthetic example that separates edge and package counts.

## 1.29.0

- Include longer loop-free routes with `why --alternatives`. Rank by edge count and package order, preserving the normal shortest-path behavior without this flag.
- Limit detours with `--max-extra-hops`. Count tied shortest paths exactly, combine with a selected branch or exclusions, and report whether eligible paths remain.
- Add a reproducible benchmark that checks a bounded result against permutations of ten intermediate packages.

## 1.28.0

- Compare all first hops with `why --branches`. Report how many shortest routes each branch has at its own best distance, including longer alternatives.
- Select one direct dependency with `--via`. Restrict target resolution, route paging and mandatory components to that branch while preserving the other branches' statistics.

## 1.27.0

- Add `export BEFORE --compare AFTER` to export joinable two-build package and edge tables. Number the union of both inputs before selecting roots.
- Distinguish leaving an application's scope from disappearing from a lockfile. Include changes to distance, role, checksum and incoming or outgoing links.
- Support `--changes-only` and `--exit-code` with CSV and JSON. Check both directions against expected graph links and verify joins after filtering.

## 1.26.0

- Stream package inventories and edge lists with `export FILE --table packages` and `--table edges`. Join them by stable snapshot-local IDs even after selecting an application or aliasing sources.
- Include role, distance, origin, checksum, duplicate counts and scoped degrees. Supply equivalent JSON rows.
- Test numeric joins, header-only outputs, quoting, non-ASCII text, legacy fields, invalid inputs and deterministic order.

## 1.25.0

- Export `workspace-diff` to [Markdown](workspace-review.md) with per-application changes, membership and edge tables, and optional traces. Support aliases, summaries and section limits.
- Clarify when the graph changes without changing shortest routes, and when `--limit` omits path examples while ordinary traces remain complete.
- Verify generated workspace reports against the local CLI and an optional Markdown parser.

## 1.24.0

- Compare exact shortest routes with `diff --routes --root NAME`. Separate distance changes from partial rerouting, gains, losses and identical path sets.
- Add `--trace NAME` to display the first lost and gained shortest paths to that package alongside its normal trace. Include both in Markdown and JSON.
- Check equal-size route changes on a synthetic studio project and verify exact counts on an exponentially large set of shortest paths.

## 1.23.0

- Compare several applications across two builds with `workspace-diff`. Map renamed roots, include new or retired applications and trace individual packages.
- Distinguish packages moving between applications from those gaining consumers, changing roles or leaving the combined scope. Track exact edges even when package counts stay constant.
- Add a second suite snapshot and verify multi-root membership against independent per-application traversals.

## 1.22.0

- Add `diff --impact` in text, JSON and Markdown. Show changed dependency lists, scope changes and upstream consumers for both snapshots.
- Report shortest paths from the selected roots and traced consumers. Keep other routes compact with reusable next hops and distances.
- Account for root version changes without reclassifying unchanged edges when switching between roots in a cycle.

## 1.21.0

- Read legacy `[metadata]` checksum strings for sourced packages. Prefer inline fields, preserve revision-specific entries and skip ambiguous Git abbreviations.
- Compare an equivalent pair of legacy and modern snapshots without treating a change in field location as a package change.

## 1.20.0

- Build a pure Python wheel alongside the standalone application and source archive, with a `lockpaths` console command and the complete example catalog.
- Verify its metadata, contents and reproducibility with standard-library tests. Exercise an optional local installation in a disposable virtual environment without a package index.
- Compare output and statuses 0, 1 and 2 across the installed command, module and single-file application.

## 1.19.0

- Count shortest paths exactly with `why --count`. Jump to an arbitrary page with `--offset` while keeping the default display and ordering intact.
- Report precise decimal counts and a reusable next offset in JSON. Keep mandatory-route analysis independent of which page is shown.
- Add a synthetic first-page and last-page benchmark and a fixture generator for layered graphs.

## 1.18.0

- Compare direct branches with `diff --by-branch --root NAME`. Track each branch's exclusive and shared reach, retained packages changing first hops and changes confined to a branch ID.
- Keep ambiguous source or version variants unpaired. Include per-branch witness paths for traced changes, with separate display limits on each side.
- Add a before-and-after example where the number of dependencies stays the same while two retained IDs move.

## 1.17.0

- Export grouped comparisons and traces in Markdown with `diff --markdown`. Combine it with `--summary` for short notes or `--limit` for bounded review sections.
- Preserve package values containing backticks and table separators. Include a generated sample verified against both the source and portable commands.

## 1.16.0

- Group both builds for manual comparison with `diff --review`. Show direct changes, duplicate transitions, same-version source changes, checksums, roles and complete edge sets by name.
- Separate endpoint changes from different links between the same package IDs. Show full totals and exact omissions for each limited section.
- Add `review-before` and `review-after` to the synthetic examples and the portable demo catalog.

## 1.15.0

- Run the four core reports on synthetic data with `demo`. Browse the catalog with `--list` or pipe an original example into another command with `--emit NAME`.
- Include the 13 named example lockfiles in the portable Python application. The source and portable release builders only include cataloged lockfiles.
- Verify each embedded file against the original and check that the built-in reports reproduce the normal CLI output.

## 1.14.0

- Explain version and source groups with `duplicates --explain --root SELECTOR`. Show every direct branch reaching each ID and identify branches that reach several versions or sources.
- Filter groups with repeated `--name` and cap expanded shortest paths with `--limit` while retaining complete branch membership.

## 1.13.0

- Export comparisons with `graph-diff` in DOT or JSON. Add nearby unchanged packages using `--context N`, or include the full union with `--context all`.
- Label source variants, changed checksums, root switches and direct/transitive role changes while retaining the same counts as `diff`.
- Include a rendered example and check all three bundled diagrams against the underlying reports.

## 1.12.0

- Pass `-` for any one lockfile to read a snapshot from standard input, including either side of `diff` or a position in `history`.
- Reject repeated single-value package selectors and identify the failing snapshot in comparison errors.
- Preserve TOML line endings and exact Unicode spellings with combining marks.

## 1.11.0

- Measure the contribution of each direct dependency with `footprint`, including shared IDs and exclusive packages that would disappear if its edge were removed.
- Show a shortest route through each contributing branch with `--target`, including detours that are longer than the overall shortest path.
- Time every CLI report with optional command filters, a portable app mode and JSON samples in the benchmark tool.

## 1.10.0

- Compare a sequence with `history`. Count all transitions alongside net changes and identify temporary IDs, reintroductions and rollbacks.
- Trace a name across builds and apply consistent source aliases across the sequence.
- Split detailed walkthroughs from the quick start, enable default test discovery and run the release checks on the portable command as well as extracted sources.

## 1.9.0

- Added `stats` for scoped graph totals, weak and strong components, cyclic groups and concrete cycle paths.
- Added direct-link rankings, rooted depth distributions and a shortest route to a farthest package.
- Verified synthetic self-loops, disconnected components and a 2,500-node cycle.

## 1.8.0

- Added forward and reverse terminal trees, cycle and shared-node labels, and canonical shortest-depth expansion.
- Added exact omission counts, independent depth and row limits and automatic ASCII connectors on narrow terminals.

## 1.7.0

- Added `workspace` to compare two or more chosen roots, with a direct/transitive matrix and exact version and source differences.
- Added optional per-root traces, a compact summary and a three-application example.
- Verified the matrix on independent transitive-closure tables and a 130-root test.

## 1.6.0

- Added `sources` to group exact package origins, count directed links between them, and distinguish split names from duplicate versions.
- Added `--alias-sources` across commands. Aliases are consistent across two snapshots within one invocation.
- Added a mixed-source example with two Git revisions and a local and registry pair.

## 1.5.0

- Added `graph` for offline DOT and JSON export with optional root, target and simulation filters.
- Marked shortest and unavoidable routes and kept disconnected packages visible in simulations.
- Included two self-contained SVG diagrams and an optional regeneration script.
- Improved truncation messages at a single omitted path and the maximum path limit.

## 1.4.0

- Handled early pipe closure and narrow output encodings at the command entry point.
- Added `simulate` for the cumulative effect of multiple package and edge exclusions. Simulations are read-only.
- Reported lost and retained dependencies, alternate paths, longer distances and reductions in duplicate-version groups.
- Made `why` and `simulate` reject exclusions outside the chosen root and clarified invalid path limits.
- Added a disconnected-cycle fixture and an independent oracle for 100 removal scenarios.

## 1.3.0

- Added `diff --summary` for compact counts and `--trace NAME` for per-crate explanations.
- Added shortest paths and changed parent links for exact package identities. Reports distinguish an absent package from one elsewhere in the lockfile.
- Added paired workspace examples and an independent oracle for 29 snapshot pairs.

## 1.2.0

- Added `why --mandatory` to identify intermediate packages and directed edges present on every path.
- Added repeatable package and edge exclusions for in-memory route comparisons, including baseline and resulting depths.
- Added a cyclic bypass example and tests for longer detours, endpoint validation and disconnected targets.

## 1.1.0

- Added `impact` for whole-file or root-scoped consumer analysis. All consumers have a deterministic next hop and minimum distance. The path limit affects only expanded local paths.
- A selected root can now resolve an otherwise ambiguous target for `why` or `impact` when just one candidate is reachable.
- Added a multiple-entry-point lockfile, an exhaustive forward-path oracle for consumer reports, and impact checks to the benchmark and release harness.

## 1.0.0

- Shipped `roots`, `deps`, `why`, `duplicates` and `diff` with text and JSON reports.
- Added a deterministic source ZIP and portable Python zipapp builder.
